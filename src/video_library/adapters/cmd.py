"""The Command Code CLI adapter — a structured-output LLM provider.

``cmd -p`` gives one-turn non-interactive output that satisfies the
``LlmProvider`` contract. Unlike codex (``--output-schema``) or hermes
(``--json-schema``), ``cmd`` has no native schema-constrained output surface.
The adapter embeds the schema and prompt directly in the instruction and
extracts JSON from the free-text response.

This is inherently less reliable than codex's guaranteed schema conformance.
The adapter handles markdown-fence-wrapped JSON, but a model that refuses or
writes prose instead of JSON is a hard failure (``CmdSchemaMismatchError``).

Sandbox:
- ``--max-turns 1`` limits the model to one response, preventing multi-turn
  tool loops.
- ``--no-session`` prevents persistent state between invocations.
- No file I/O — prompt and schema are inlined, so the model has no tool access.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

DEFAULT_MODEL = "deepseek-v4-flash"
DEFAULT_REASONING_EFFORT = "high"
DEFAULT_TIMEOUT_SECONDS = 1200

# The reasoning-effort values that ``cmd --effort`` accepts for DeepSeek models.
CMD_REASONING_EFFORTS: tuple[str, ...] = ("high", "max")

# Safety limit before spawning a subprocess. Transcripts larger than this
# are rejected rather than sent to a provider that cannot handle them.
MAX_PROMPT_CHARS = 2_000_000


class CmdError(RuntimeError):
    """The cmd subprocess failed or returned something unusable."""


class CmdUsageError(CmdError):
    """A configuration or invocation error, raised before any provider contact."""


class CmdProviderError(CmdError):
    """The provider call failed (network, auth, capacity, timeout)."""


class CmdSchemaMismatchError(CmdError):
    """The provider returned a body that was neither JSON nor a JSON object."""


@dataclass(frozen=True, slots=True)
class CmdResponse:
    output: dict[str, Any]
    input_tokens: int | None
    output_tokens: int | None


def find_executable(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    found = shutil.which("cmd")
    if found is None:
        raise FileNotFoundError("cmd is not on PATH")
    return Path(found)


def _extract_json(raw: str) -> dict[str, Any]:
    """Extract a JSON object from free-text output.

    Tries a direct parse first, then strips markdown fences, then fails.
    """
    stripped = raw.strip()
    try:
        result = json.loads(stripped)
    except json.JSONDecodeError:
        pass
    else:
        if isinstance(result, dict):
            return result
        raise CmdSchemaMismatchError(
            f"expected a JSON object, got {type(result).__name__}"
        )

    # Strip markdown fences: ```json ... ``` or ``` ... ```
    fence_pattern = re.compile(r"```(?:json)?\s*\n?(.*?)\n?```", re.DOTALL)
    match = fence_pattern.search(stripped)
    if match:
        inner = match.group(1).strip()
        try:
            result = json.loads(inner)
        except json.JSONDecodeError as exc:
            raise CmdSchemaMismatchError(
                f"markdown-fence content is not valid JSON: {inner[:300]}"
            ) from exc
        if isinstance(result, dict):
            return result
        raise CmdSchemaMismatchError(
            f"expected a JSON object inside markdown fence, got {type(result).__name__}"
        )

    raise CmdSchemaMismatchError(
        f"cmd returned non-JSON: {stripped[:300]}"
    )


class _Runner(Protocol):
    """A subprocess seam so unit tests can drive the adapter without the real CLI."""

    def __call__(
        self,
        command: list[str],
        *,
        capture_output: bool,
        text: bool,
        timeout: int,
        check: bool,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]: ...


def _default_runner(
    command: list[str],
    *,
    capture_output: bool,
    text: bool,
    timeout: int,
    check: bool,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=capture_output,
        text=text,
        timeout=timeout,
        check=check,
        cwd=cwd,
    )


class CmdLlmProvider:
    """One structured call per invocation. No tools, no conversation, no retry."""

    name = "cmd"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        executable: str | Path | None = None,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
        runner: _Runner | None = None,
    ) -> None:
        self.model = model
        self._executable = find_executable(executable)
        self._timeout = timeout_seconds
        self._reasoning_effort = reasoning_effort
        self._runner: _Runner = runner or _default_runner

    @property
    def model_options(self) -> dict[str, Any]:
        """The settings this provider will actually send. Stored as provenance."""
        return {"reasoning_effort": self._reasoning_effort, "recorded": "observed"}

    def structured_output(self, prompt: str, schema: dict[str, Any]) -> CmdResponse:
        if len(prompt) > MAX_PROMPT_CHARS:
            raise CmdUsageError(
                f"prompt exceeds the pre-call input guard "
                f"({len(prompt)} > {MAX_PROMPT_CHARS} chars)"
            )

        instruction = (
            "Produce a single JSON object matching this schema:\n\n"
            f"{json.dumps(schema)}\n\n"
            "--- PROMPT ---\n"
            f"{prompt}\n"
            "--- END ---\n\n"
            "Output ONLY the JSON object. No markdown fences, no commentary."
        )

        command = [
            str(self._executable),
            "-p",
            "--no-session",
            "--output-format", "text",
            "--max-turns", "1",
            "-m", self.model,
            "--effort", self._reasoning_effort,
            instruction,
        ]

        try:
            completed = self._runner(
                command,
                capture_output=True,
                text=True,
                timeout=self._timeout,
                check=False,
                cwd=Path(tempfile.gettempdir()),
            )
        except subprocess.TimeoutExpired as exc:
            raise CmdProviderError(
                f"cmd timed out after {self._timeout}s"
            ) from exc
        except OSError as exc:
            raise CmdProviderError(
                f"cmd failed to start: {exc}"
            ) from exc

        if completed.returncode == 8:
            # Exit code 8 = max-turns reached before output. The model
            # may have started generating but was cut short. Retryable.
            stderr = completed.stderr.strip() or "no stderr"
            raise CmdProviderError(
                f"cmd hit max-turns limit (exit 8): {stderr[:500]}"
            )
        if completed.returncode != 0:
            stderr = completed.stderr.strip() or "no stderr"
            raise CmdProviderError(
                f"cmd exited {completed.returncode}: {stderr[:500]}"
            )

        output = _extract_json(completed.stdout)
        return CmdResponse(
            output=output,
            input_tokens=None,
            output_tokens=None,
        )
