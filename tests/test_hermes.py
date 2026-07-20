"""Tests for the Hermes LLM adapter.

The adapter is exercised through a fake runner, so no real Hermes CLI or
network call ever happens in unit tests. The runner records the command it
was called with and the response it should fabricate — that is the
"subprocess construction" contract the worker relies on.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from video_library.adapters.hermes import (
    HERMES_DEFAULT_REASONING_EFFORT,
    HERMES_DEFAULT_TIMEOUT_SECONDS,
    HERMES_PINNED_PROVIDER,
    HERMES_REASONING_EFFORTS,
    HermesError,
    HermesLlmProvider,
    HermesProviderError,
    HermesResponseInvalidError,
    HermesSchemaMismatchError,
    HermesUsageError,
)
from video_library.adapters.hermes_catalogue import MAX_PROMPT_CHARS


class _FakeRunner:
    def __init__(self, *, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        command: list[str],
        *,
        input: str,
        timeout: float,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(
            {
                "command": list(command),
                "input": input,
                "timeout": timeout,
                "cwd": str(cwd),
            }
        )
        return subprocess.CompletedProcess(
            args=command, returncode=self.returncode, stdout=self.stdout, stderr=self.stderr
        )


def _provider(runner: _FakeRunner, **overrides: Any) -> HermesLlmProvider:
    kwargs: dict[str, Any] = {
        "model": "qwen3-32b",
        "timeout_seconds": 30,
        "reasoning_effort": "medium",
        "runner": runner,
        "executable": "/bin/hermes",
    }
    kwargs.update(overrides)
    return HermesLlmProvider(**kwargs)


# ---------------------------------------------------------------------------
# Subprocess construction
# ---------------------------------------------------------------------------


def test_subprocess_includes_all_explicit_flags(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout='{"ok": true}')
    provider = _provider(runner)
    provider.structured_output("hi", {"type": "object"})
    assert runner.calls, "runner was never called"
    call = runner.calls[0]
    cmd = call["command"]
    # Every flag is always sent. Omitting does not mean "default"; it
    # means Hermes resolves from the user's local config.
    assert cmd[0] == "/bin/hermes"
    # --json-schema and --prompt-file point inside the worker's private temp
    # directory; the prompt must not reach argv.
    assert "--json-schema" in cmd
    assert "--prompt-file" in cmd
    assert "--no-tools" in cmd
    assert "--provider" in cmd
    assert cmd[cmd.index("--provider") + 1] == HERMES_PINNED_PROVIDER
    assert "--model" in cmd
    assert cmd[cmd.index("--model") + 1] == "qwen3-32b"
    assert "--reasoning-effort" in cmd
    assert cmd[cmd.index("--reasoning-effort") + 1] == "medium"
    assert "--oneshot-timeout" in cmd
    # Prompt must be off argv.
    assert "hi" not in cmd
    # Hard kill grace is +5s above Hermes's own deadline.
    assert call["timeout"] == 30 + 5
    # The subprocess runs in a fresh private tempdir, not the project
    # root. The directory is created and cleaned up by the adapter; we
    # only check that it is under /tmp and follows the adapter's prefix.
    cwd = Path(call["cwd"])
    assert str(cwd).startswith("/tmp/"), f"cwd is not a /tmp tempdir: {cwd}"
    assert "video-library-llm-" in cwd.name, f"cwd lacks the adapter's tempdir prefix: {cwd}"
    # argv never contains the prompt itself; it goes through the file.
    schema_idx = cmd.index("--json-schema") + 1
    prompt_idx = cmd.index("--prompt-file") + 1
    schema_path = Path(cmd[schema_idx])
    prompt_path = Path(cmd[prompt_idx])
    # Both paths point inside the same private tempdir the adapter set up.
    assert schema_path.parent == Path(call["cwd"])
    assert prompt_path.parent == Path(call["cwd"])
    assert schema_path.name == "schema.json"
    assert prompt_path.name == "prompt.txt"


def test_reasoning_efforts_are_exactly_low_medium_high() -> None:
    assert HERMES_REASONING_EFFORTS == ("low", "medium", "high")
    assert HERMES_DEFAULT_REASONING_EFFORT == "high"


def test_invalid_reasoning_effort_raises_usage_error(tmp_path: Path) -> None:
    with pytest.raises(HermesUsageError):
        _provider(_FakeRunner(), reasoning_effort="ultra")
    with pytest.raises(HermesUsageError):
        _provider(_FakeRunner(), reasoning_effort="high-2")


def test_invalid_timeout_raises_usage_error() -> None:
    with pytest.raises(HermesUsageError):
        _provider(_FakeRunner(), timeout_seconds=0)
    with pytest.raises(HermesUsageError):
        _provider(_FakeRunner(), timeout_seconds=-1)


def test_provider_pinned_always_ollama_cloud() -> None:
    runner = _FakeRunner()
    provider = _provider(runner)
    assert provider.model_options["provider"] == "ollama-cloud"


def test_model_options_includes_effort() -> None:
    runner = _FakeRunner()
    provider = _provider(runner, reasoning_effort="low")
    assert provider.model_options["reasoning_effort"] == "low"


def test_explicit_timeout_passed_through() -> None:
    runner = _FakeRunner(returncode=0, stdout='{"ok": true}')
    provider = _provider(runner, timeout_seconds=120)
    provider.structured_output("hi", {"type": "object"})
    assert runner.calls[0]["command"][runner.calls[0]["command"].index("--oneshot-timeout") + 1] == "120"


# ---------------------------------------------------------------------------
# Result parsing
# ---------------------------------------------------------------------------


def test_success_returns_parsed_object() -> None:
    runner = _FakeRunner(
        returncode=0,
        stdout='{"title": "t", "summary_short": "s", "learning_document": "d", '
        '"sections": [], "topics": [], "entities": [], "keywords": [], '
        '"content_type": "tutorial", "level": "beginner", "purpose": ["learning"], "language": "en"}',
    )
    provider = _provider(runner)
    response = provider.structured_output("hi", {"type": "object"})
    assert response.output["title"] == "t"
    # The structured one-shot surface has no documented token channel;
    # we report None and the worker coalesces with ``or 0``.
    assert response.input_tokens is None
    assert response.output_tokens is None


def test_success_with_empty_stdout_is_a_mismatch() -> None:
    runner = _FakeRunner(returncode=0, stdout="")
    provider = _provider(runner)
    with pytest.raises(HermesSchemaMismatchError):
        provider.structured_output("hi", {"type": "object"})


def test_success_with_non_json_is_a_mismatch() -> None:
    runner = _FakeRunner(returncode=0, stdout="not json")
    provider = _provider(runner)
    with pytest.raises(HermesSchemaMismatchError):
        provider.structured_output("hi", {"type": "object"})


def test_success_with_non_object_json_is_a_mismatch() -> None:
    runner = _FakeRunner(returncode=0, stdout="[1, 2, 3]")
    provider = _provider(runner)
    with pytest.raises(HermesSchemaMismatchError):
        provider.structured_output("hi", {"type": "object"})


@pytest.mark.parametrize(
    "code,exc",
    [
        (2, HermesUsageError),
        (3, HermesProviderError),
        (4, HermesSchemaMismatchError),
        (5, HermesResponseInvalidError),
    ],
)
def test_documented_exit_codes_map_to_distinct_errors(code: int, exc: type[HermesError]) -> None:
    runner = _FakeRunner(returncode=code, stdout="", stderr=f"simulated exit {code}")
    provider = _provider(runner)
    with pytest.raises(exc):
        provider.structured_output("hi", {"type": "object"})


def test_unknown_exit_code_is_a_generic_error() -> None:
    runner = _FakeRunner(returncode=99, stdout="", stderr="???")
    provider = _provider(runner)
    with pytest.raises(HermesError) as excinfo:
        provider.structured_output("hi", {"type": "object"})
    assert "exited 99" in str(excinfo.value)


def test_subprocess_timeout_is_a_provider_error() -> None:
    def boom(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=["hermes"], timeout=35)

    provider = HermesLlmProvider(
        model="qwen3-32b",
        timeout_seconds=30,
        reasoning_effort="medium",
        runner=boom,
        executable="/bin/hermes",
    )
    with pytest.raises(HermesProviderError):
        provider.structured_output("hi", {"type": "object"})


# ---------------------------------------------------------------------------
# Pre-call input guard
# ---------------------------------------------------------------------------


def test_oversized_prompt_raises_usage_error_without_spawning_subprocess() -> None:
    runner = _FakeRunner()
    provider = _provider(runner)
    big = "a" * 3_000_000  # well above MAX_PROMPT_CHARS
    with pytest.raises(HermesUsageError):
        provider.structured_output(big, {"type": "object"})
    assert runner.calls == [], "subprocess must not be spawned for an oversized prompt"


def test_prompt_at_exact_budget_runs() -> None:
    runner = _FakeRunner(returncode=0, stdout='{"x": 1}')
    provider = _provider(runner)
    boundary = "a" * MAX_PROMPT_CHARS
    response = provider.structured_output(boundary, {"type": "object"})
    assert response.output == {"x": 1}
    assert len(runner.calls) == 1


# ---------------------------------------------------------------------------
# Defaults & defaults invariants
# ---------------------------------------------------------------------------


def test_default_timeout_is_one_hour() -> None:
    # Tunable, but the documented ceiling is one hour so a real hang still
    # trips it. If you change this, update the ADR.
    assert HERMES_DEFAULT_TIMEOUT_SECONDS == 3600


def test_provider_name_is_hermes() -> None:
    runner = _FakeRunner()
    assert _provider(runner).name == "hermes"
