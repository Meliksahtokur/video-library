"""Tests for the ZCode (zcode) LLM adapter.

The adapter is exercised through a fake runner and a tmp config fixture, so
no real zcode CLI, real ``~/.zcode`` config, or network call ever happens in
unit tests. The runner records the command, env, and cwd it was called with
and returns a fabricated subprocess result.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from video_library.adapters.zcode import (
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    DEFAULT_TIMEOUT_SECONDS,
    MAX_PROMPT_CHARS,
    ZCODE_MODELS,
    ZCODE_REASONING_EFFORTS,
    ZcodeError,
    ZcodeLlmProvider,
    ZcodeProviderError,
    ZcodeSchemaMismatchError,
    ZcodeUsageError,
    _extract_json,
)


def _write_config(tmp_path: Path, **overrides: Any) -> Path:
    """Write a realistic fake user config.json under a tmp path."""
    config: dict[str, Any] = {
        "provider": {
            "zai": {
                "kind": "anthropic",
                "options": {"apiKey": "sk-test-123", "baseURL": "https://api.example"},
            }
        },
        "model": {"main": "zai/glm-5.1", "lite": "zai/glm-5.1-flash"},
        "mcp": {"tools-bank": {"command": "some-mcp-server"}},
        "plugins": {"official": {"enabled": True}},
    }
    config.update(overrides)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


def _envelope(
    response: str = '{"title": "t", "summary_short": "s"}',
    *,
    status: str = "idle",
    usage: dict[str, int] | None = None,
) -> str:
    return json.dumps(
        {
            "sessionId": "sess-1",
            "response": response,
            "usage": usage if usage is not None else {"inputTokens": 11, "outputTokens": 5},
            "projection": {"status": status},
        }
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
        cwd: Path,
        env: dict[str, str],
        timeout: int,
        capture_output: bool,
        text: bool,
    ) -> subprocess.CompletedProcess[str]:
        # Snapshot the isolated config now: the provider deletes its temp
        # dirs before returning, so post-call reads would miss them.
        home = Path(env["HOME"])
        isolated_config = home / ".zcode" / "cli" / "config.json"
        self.calls.append(
            {
                "command": list(command),
                "cwd": str(cwd),
                "env": dict(env),
                "timeout": timeout,
                "capture_output": capture_output,
                "text": text,
                "isolated_config": (
                    json.loads(isolated_config.read_text(encoding="utf-8"))
                    if isolated_config.is_file()
                    else None
                ),
                "cwd_entries": sorted(p.name for p in Path(cwd).iterdir()),
            }
        )
        return subprocess.CompletedProcess(
            args=command, returncode=self.returncode, stdout=self.stdout, stderr=self.stderr
        )


def _provider(runner: _FakeRunner, config: Path, **overrides: Any) -> ZcodeLlmProvider:
    kwargs: dict[str, Any] = {
        "model": "glm-5.3",
        "timeout_seconds": 30,
        "reasoning_effort": "default",
        "runner": runner,
        "executable": "/usr/bin/zcode",
        "config_path": config,
    }
    kwargs.update(overrides)
    return ZcodeLlmProvider(**kwargs)


# ---------------------------------------------------------------------------
# Subprocess construction
# ---------------------------------------------------------------------------


def test_subprocess_includes_all_explicit_flags(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    config = _write_config(tmp_path)
    provider = _provider(runner, config)
    provider.structured_output("hi", {"type": "object"})
    assert runner.calls, "runner was never called"
    call = runner.calls[0]
    command = call["command"]
    assert command[0] == "/usr/bin/zcode"
    # The equals form of --prompt is required by the headless parser.
    assert command[1].startswith("--prompt=")
    # Schema and prompt are embedded in the instruction.
    assert "--- PROMPT ---" in command[1]
    assert "--- END ---" in command[1]
    assert '"type": "object"' in command[1]
    assert command[2] == "--json"
    assert command[3] == "--no-color"
    assert command[4] == "--cwd"
    assert command[5] == call["cwd"]
    # No rejected flags ever appear.
    for banned in ("--model", "--settings", "--max-turns", "--allowed-tools"):
        assert banned not in [arg.split("=")[0] for arg in command]
    # Runner kwargs pass through.
    assert call["timeout"] == 30
    assert call["capture_output"] is True
    assert call["text"] is True


def test_env_home_points_inside_isolated_temp_home(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    config = _write_config(tmp_path)
    provider = _provider(runner, config)
    provider.structured_output("hi", {"type": "object"})
    env = runner.calls[0]["env"]
    assert env["HOME"] != os.environ.get("HOME")
    assert "video-library-zcode-home-" in env["HOME"]
    # The rest of the environment is preserved.
    for key, value in os.environ.items():
        if key != "HOME":
            assert env[key] == value


def test_isolated_config_drops_mcp_and_plugins_and_pins_model(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    config = _write_config(tmp_path)
    provider = _provider(runner, config, model="glm-5.3-flash")
    provider.structured_output("hi", {"type": "object"})
    derived = runner.calls[0]["isolated_config"]
    assert "mcp" not in derived
    assert "plugins" not in derived
    # model.main overridden to zai/<model>; existing lite preserved.
    assert derived["model"] == {"main": "zai/glm-5.3-flash", "lite": "zai/glm-5.1-flash"}
    # Credentials carried over untouched.
    assert derived["provider"]["zai"]["options"]["apiKey"] == "sk-test-123"


def test_isolated_config_defaults_lite_when_absent(tmp_path: Path) -> None:
    config = _write_config(tmp_path)
    config.write_text(
        json.dumps(
            {
                "provider": {"zai": {"kind": "anthropic", "options": {"apiKey": "k"}}},
                "mcp": {},
            }
        ),
        encoding="utf-8",
    )
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    provider = _provider(runner, config)
    provider.structured_output("hi", {"type": "object"})
    derived = runner.calls[0]["isolated_config"]
    assert derived["model"] == {"main": "zai/glm-5.3", "lite": "zai/glm-5.3-flash"}


def test_cwd_is_an_empty_workdir_distinct_from_home(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    config = _write_config(tmp_path)
    provider = _provider(runner, config)
    provider.structured_output("hi", {"type": "object"})
    call = runner.calls[0]
    cwd = Path(call["cwd"])
    home = Path(call["env"]["HOME"])
    assert cwd != home
    assert call["cwd_entries"] == []


# ---------------------------------------------------------------------------
# JSON extraction
# ---------------------------------------------------------------------------


def test_extract_json_direct_object() -> None:
    result = _extract_json('{"a": 1, "b": 2}')
    assert result == {"a": 1, "b": 2}


def test_extract_json_from_markdown_fence_json_tag() -> None:
    result = _extract_json('```json\n{"title": "hello"}\n```')
    assert result == {"title": "hello"}


def test_extract_json_from_markdown_fence_no_tag() -> None:
    result = _extract_json('```\n{"key": "val"}\n```')
    assert result == {"key": "val"}


def test_extract_json_from_markdown_fence_with_surrounding_prose() -> None:
    result = _extract_json('Here you go:\n```json\n{"a": 1}\n```\nDone!')
    assert result == {"a": 1}


def test_extract_json_non_json_text_fails() -> None:
    with pytest.raises(ZcodeSchemaMismatchError):
        _extract_json("I'm sorry, I cannot do that.")


def test_extract_json_array_inside_fence_fails() -> None:
    with pytest.raises(ZcodeSchemaMismatchError):
        _extract_json("```json\n[1, 2, 3]\n```")


def test_extract_json_array_fails() -> None:
    with pytest.raises(ZcodeSchemaMismatchError):
        _extract_json("[1, 2, 3]")


def test_extract_json_empty_string_fails() -> None:
    with pytest.raises(ZcodeSchemaMismatchError):
        _extract_json("")


# ---------------------------------------------------------------------------
# Result parsing (through structured_output)
# ---------------------------------------------------------------------------


def test_success_returns_parsed_object_and_token_counts(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope(usage={"inputTokens": 11, "outputTokens": 5}))
    provider = _provider(runner, _write_config(tmp_path))
    response = provider.structured_output("hi", {"type": "object"})
    assert response.output == {"title": "t", "summary_short": "s"}
    assert response.input_tokens == 11
    assert response.output_tokens == 5


def test_success_with_markdown_fence_json_in_response(tmp_path: Path) -> None:
    runner = _FakeRunner(
        returncode=0,
        stdout=_envelope(response='```json\n{"title": "t", "summary_short": "s"}\n```'),
    )
    provider = _provider(runner, _write_config(tmp_path))
    response = provider.structured_output("hi", {"type": "object"})
    assert response.output == {"title": "t", "summary_short": "s"}


def test_missing_usage_leaves_token_counts_none(tmp_path: Path) -> None:
    envelope = json.dumps(
        {"sessionId": "s", "response": '{"x": 1}', "projection": {"status": "idle"}}
    )
    runner = _FakeRunner(returncode=0, stdout=envelope)
    provider = _provider(runner, _write_config(tmp_path))
    response = provider.structured_output("hi", {"type": "object"})
    assert response.output == {"x": 1}
    assert response.input_tokens is None
    assert response.output_tokens is None


def test_nonzero_exit_is_provider_error_with_stderr_snippet(tmp_path: Path) -> None:
    runner = _FakeRunner(
        returncode=1,
        stdout="",
        stderr="ProviderBusinessError: [1214][modelCode: does not exist]",
    )
    provider = _provider(runner, _write_config(tmp_path))
    with pytest.raises(ZcodeProviderError, match="exited 1.*ProviderBusinessError"):
        provider.structured_output("hi", {"type": "object"})


def test_nonzero_exit_truncates_stderr_snippet(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=1, stdout="", stderr="x" * 1000)
    provider = _provider(runner, _write_config(tmp_path))
    with pytest.raises(ZcodeProviderError) as excinfo:
        provider.structured_output("hi", {"type": "object"})
    assert "x" * 300 in str(excinfo.value)
    assert "x" * 301 not in str(excinfo.value)


def test_empty_stdout_is_provider_error(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout="", stderr="")
    provider = _provider(runner, _write_config(tmp_path))
    with pytest.raises(ZcodeProviderError, match="empty"):
        provider.structured_output("hi", {"type": "object"})


def test_invalid_json_envelope_is_provider_error(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout="not an envelope", stderr="")
    provider = _provider(runner, _write_config(tmp_path))
    with pytest.raises(ZcodeProviderError, match="envelope"):
        provider.structured_output("hi", {"type": "object"})


def test_non_idle_projection_is_provider_error(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope(status="waiting"))
    provider = _provider(runner, _write_config(tmp_path))
    with pytest.raises(ZcodeProviderError, match="waiting"):
        provider.structured_output("hi", {"type": "object"})


def test_subprocess_timeout_is_provider_error(tmp_path: Path) -> None:
    def boom(*_args: Any, **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=["zcode"], timeout=35)

    provider = ZcodeLlmProvider(
        model="glm-5.3",
        timeout_seconds=30,
        reasoning_effort="default",
        runner=boom,
        executable="/usr/bin/zcode",
        config_path=_write_config(tmp_path),
    )
    with pytest.raises(ZcodeProviderError, match="timed out"):
        provider.structured_output("hi", {"type": "object"})


def test_response_without_json_is_schema_mismatch(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope(response="Sure, here you go"))
    provider = _provider(runner, _write_config(tmp_path))
    with pytest.raises(ZcodeSchemaMismatchError):
        provider.structured_output("hi", {"type": "object"})


# ---------------------------------------------------------------------------
# Pre-call guards (user config)
# ---------------------------------------------------------------------------


def test_missing_config_file_is_usage_error_without_spawning(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    provider = _provider(runner, tmp_path / "absent.json")
    with pytest.raises(ZcodeUsageError, match="zcode login"):
        provider.structured_output("hi", {"type": "object"})
    assert runner.calls == []


def test_config_without_zai_provider_is_usage_error(tmp_path: Path) -> None:
    config = _write_config(tmp_path, provider={"other": {}})
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    provider = _provider(runner, config)
    with pytest.raises(ZcodeUsageError, match="apiKey"):
        provider.structured_output("hi", {"type": "object"})
    assert runner.calls == []


def test_config_without_api_key_is_usage_error(tmp_path: Path) -> None:
    config = _write_config(
        tmp_path,
        provider={"zai": {"kind": "anthropic", "options": {"baseURL": "https://x"}}},
    )
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    provider = _provider(runner, config)
    with pytest.raises(ZcodeUsageError, match="apiKey"):
        provider.structured_output("hi", {"type": "object"})
    assert runner.calls == []


def test_config_with_invalid_json_is_usage_error(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text("not json", encoding="utf-8")
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    provider = _provider(runner, config)
    with pytest.raises(ZcodeUsageError):
        provider.structured_output("hi", {"type": "object"})
    assert runner.calls == []


# ---------------------------------------------------------------------------
# Pre-call input guard
# ---------------------------------------------------------------------------


def test_oversized_prompt_raises_usage_error_without_spawning_subprocess(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope())
    provider = _provider(runner, _write_config(tmp_path))
    big = "a" * (MAX_PROMPT_CHARS + 1)
    with pytest.raises(ZcodeUsageError):
        provider.structured_output(big, {"type": "object"})
    assert runner.calls == [], "subprocess must not be spawned for an oversized prompt"


def test_prompt_at_exact_budget_runs(tmp_path: Path) -> None:
    runner = _FakeRunner(returncode=0, stdout=_envelope(response='{"x": 1}'))
    provider = _provider(runner, _write_config(tmp_path))
    boundary = "a" * MAX_PROMPT_CHARS
    response = provider.structured_output(boundary, {"type": "object"})
    assert response.output == {"x": 1}
    assert len(runner.calls) == 1


# ---------------------------------------------------------------------------
# Defaults & invariants
# ---------------------------------------------------------------------------


def test_default_timeout_is_1200() -> None:
    assert DEFAULT_TIMEOUT_SECONDS == 1200


def test_models_tuple() -> None:
    assert ZCODE_MODELS == ("glm-5.3", "glm-5.3-flash")


def test_default_model() -> None:
    assert DEFAULT_MODEL == "glm-5.3"


def test_reasoning_efforts_are_nominal_default_only() -> None:
    assert ZCODE_REASONING_EFFORTS == ("default",)
    assert DEFAULT_REASONING_EFFORT == "default"


def test_provider_name_is_zcode(tmp_path: Path) -> None:
    runner = _FakeRunner()
    assert _provider(runner, _write_config(tmp_path)).name == "zcode"


def test_model_options_shape(tmp_path: Path) -> None:
    runner = _FakeRunner()
    provider = _provider(runner, _write_config(tmp_path))
    assert provider.model_options == {
        "reasoning_effort": "default",
        "provider": "zai",
        "recorded": "observed",
    }


def test_error_hierarchy() -> None:
    assert issubclass(ZcodeUsageError, ZcodeError)
    assert issubclass(ZcodeProviderError, ZcodeError)
    assert issubclass(ZcodeSchemaMismatchError, ZcodeError)
    assert issubclass(ZcodeError, RuntimeError)
