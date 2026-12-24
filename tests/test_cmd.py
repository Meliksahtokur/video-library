"""Tests for the Command Code (cmd) LLM adapter.

The adapter is exercised through a fake runner, so no real cmd CLI or
network call ever happens in unit tests. The runner records the command it
was called with and the response it should fabricate.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from video_library.adapters.cmd import (
    CMD_REASONING_EFFORTS,
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    DEFAULT_TIMEOUT_SECONDS,
    MAX_PROMPT_CHARS,
    CmdError,
    CmdLlmProvider,
    CmdProviderError,
    CmdSchemaMismatchError,
    CmdUsageError,
    _extract_json,
)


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
        capture_output: bool,
        text: bool,
        timeout: int,
        check: bool,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(
            {
                "command": list(command),
                "timeout": timeout,
                "cwd": str(cwd),
            }
        )
        return subprocess.CompletedProcess(
            args=command, returncode=self.returncode, stdout=self.stdout, stderr=self.stderr
        )


def _provider(runner: _FakeRunner, **overrides: Any) -> CmdLlmProvider:
    kwargs: dict[str, Any] = {
        "model": "deepseek-v4-flash",
        "timeout_seconds": 30,
        "reasoning_effort": "high",
        "runner": runner,
        "executable": "/usr/bin/cmd",
    }
    kwargs.update(overrides)
    return CmdLlmProvider(**kwargs)


# ---------------------------------------------------------------------------
# Subprocess construction
# ---------------------------------------------------------------------------


def test_subprocess_includes_all_explicit_flags() -> None:
    runner = _FakeRunner(returncode=0, stdout='{"ok": true}')
    provider = _provider(runner)
    provider.structured_output("hi", {"type": "object"})
    assert runner.calls, "runner was never called"
    call = runner.calls[0]
    command = call["command"]
    assert command[0] == "/usr/bin/cmd"
    assert "-p" in command
    assert "--no-session" not in command
    assert "--output-format" in command
    assert command[command.index("--output-format") + 1] == "text"
    assert "--max-turns" in command
    assert command[command.index("--max-turns") + 1] == "1"
    assert "-m" in command
    assert command[command.index("-m") + 1] == "deepseek-v4-flash"
    assert "--effort" in command
    assert command[command.index("--effort") + 1] == "high"
    # Schema and prompt are embedded in the instruction, not files.
    assert "--- PROMPT ---" in command[-1]
    assert "--- END ---" in command[-1]
    # Timeout passed through.
    assert call["timeout"] == 30


# ---------------------------------------------------------------------------
# JSON extraction
# ---------------------------------------------------------------------------


def test_extract_json_direct_object() -> None:
    result = _extract_json('{"a": 1, "b": 2}')
    assert result == {"a": 1, "b": 2}


def test_extract_json_with_whitespace() -> None:
    result = _extract_json('  \n{"x": "y"}\n  ')
    assert result == {"x": "y"}


def test_extract_json_from_markdown_fence_json_tag() -> None:
    result = _extract_json('```json\n{"title": "hello"}\n```')
    assert result == {"title": "hello"}


def test_extract_json_from_markdown_fence_no_tag() -> None:
    result = _extract_json('```\n{"key": "val"}\n```')
    assert result == {"key": "val"}


def test_extract_json_from_markdown_fence_with_surrounding_text() -> None:
    result = _extract_json(
        'Here is the output:\n```json\n{"a": 1}\n```\nHope that helps!'
    )
    assert result == {"a": 1}


def test_extract_json_non_json_text_fails() -> None:
    with pytest.raises(CmdSchemaMismatchError):
        _extract_json("I'm sorry, I cannot do that.")


def test_extract_json_array_fails() -> None:
    with pytest.raises(CmdSchemaMismatchError):
        _extract_json("[1, 2, 3]")


def test_extract_json_fence_with_invalid_inner() -> None:
    with pytest.raises(CmdSchemaMismatchError):
        _extract_json("```json\nnot json at all\n```")


def test_extract_json_empty_string_fails() -> None:
    with pytest.raises(CmdSchemaMismatchError):
        _extract_json("")


def test_extract_json_array_inside_fence_fails() -> None:
    with pytest.raises(CmdSchemaMismatchError):
        _extract_json("```json\n[1, 2, 3]\n```")


# ---------------------------------------------------------------------------
# Result parsing (through structured_output)
# ---------------------------------------------------------------------------


def test_success_returns_parsed_object() -> None:
    runner = _FakeRunner(
        returncode=0,
        stdout='{"title": "t", "summary_short": "s"}',
    )
    provider = _provider(runner)
    response = provider.structured_output("hi", {"type": "object"})
    assert response.output == {"title": "t", "summary_short": "s"}
    assert response.input_tokens is None
    assert response.output_tokens is None


def test_success_with_markdown_fence_json() -> None:
    runner = _FakeRunner(
        returncode=0,
        stdout='```json\n{"title": "t", "summary_short": "s"}\n```',
    )
    provider = _provider(runner)
    response = provider.structured_output("hi", {"type": "object"})
    assert response.output == {"title": "t", "summary_short": "s"}


def test_nonzero_exit_is_provider_error() -> None:
    runner = _FakeRunner(returncode=1, stdout="", stderr="something broke")
    provider = _provider(runner)
    with pytest.raises(CmdProviderError, match="exited 1"):
        provider.structured_output("hi", {"type": "object"})


def test_subprocess_timeout_is_provider_error() -> None:
    def boom(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=["cmd"], timeout=35)

    provider = CmdLlmProvider(
        model="deepseek-v4-flash",
        timeout_seconds=30,
        reasoning_effort="high",
        runner=boom,
        executable="/usr/bin/cmd",
    )
    with pytest.raises(CmdProviderError):
        provider.structured_output("hi", {"type": "object"})


def test_non_json_response_is_schema_mismatch() -> None:
    runner = _FakeRunner(returncode=0, stdout="Sure, here is the output")
    provider = _provider(runner)
    with pytest.raises(CmdSchemaMismatchError):
        provider.structured_output("hi", {"type": "object"})


# ---------------------------------------------------------------------------
# Pre-call input guard
# ---------------------------------------------------------------------------


def test_oversized_prompt_raises_usage_error_without_spawning_subprocess() -> None:
    runner = _FakeRunner()
    provider = _provider(runner)
    big = "a" * 3_000_000
    with pytest.raises(CmdUsageError):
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
# Defaults & invariants
# ---------------------------------------------------------------------------


def test_default_timeout_is_1200() -> None:
    assert DEFAULT_TIMEOUT_SECONDS == 1200


def test_default_model_is_deepseek() -> None:
    assert DEFAULT_MODEL == "deepseek-v4-flash"


def test_default_reasoning_effort_is_high() -> None:
    assert DEFAULT_REASONING_EFFORT == "high"


def test_reasoning_efforts_are_high_and_max() -> None:
    assert CMD_REASONING_EFFORTS == ("high", "max")


def test_provider_name_is_cmd() -> None:
    runner = _FakeRunner()
    assert _provider(runner).name == "cmd"


def test_model_options_includes_effort() -> None:
    runner = _FakeRunner()
    provider = _provider(runner, reasoning_effort="high")
    assert provider.model_options["reasoning_effort"] == "high"
    assert provider.model_options["recorded"] == "observed"
