"""The Codex CLI adapter — a structured-output LLM provider.

`codex exec --output-schema` gives schema-constrained JSON from a non-interactive
subprocess, which fits `LlmProvider` directly. But note what it actually is: an
agent harness, not an API endpoint. It carries its own system scaffolding (~120k
input tokens before our prompt) and it can execute model-generated shell
commands.

That matters here because the prompt contains an untrusted transcript
(`security-and-privacy.md`: transcript text is data, never instructions). So this
adapter pins the blast radius as small as the tool allows:

- `mcp_servers={}` — no external tools reachable from the call;
- `--sandbox read-only` — model-generated commands cannot write;
- an empty working directory — nothing of ours is sitting next to it;
- `--ephemeral` — no session state carried between videos.

A plain API call would be the better fit for this job and would remove the shell
entirely. This adapter exists because it is what we have; it is not the argument
that it is ideal.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_MODEL = "gpt-5.6-sol"
DEFAULT_REASONING_EFFORT = "high"
# The learning document is open-ended and can run long, so one call may take
# several minutes. This ceiling is generous on purpose; a real hang still trips it.
DEFAULT_TIMEOUT_SECONDS = 1200


class CodexError(RuntimeError):
    """The codex subprocess failed or returned something unusable."""


@dataclass(frozen=True, slots=True)
class CodexResponse:
    output: dict[str, Any]
    input_tokens: int | None
    output_tokens: int | None


def find_executable(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    found = shutil.which("codex")
    if found is None:
        raise FileNotFoundError("codex is not on PATH")
    return Path(found)


def _usage(events: str) -> tuple[int | None, int | None]:
    """Pull token counts out of the JSONL event stream, for provenance."""
    for line in events.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") != "turn.completed":
            continue
        usage = event.get("usage") or {}
        return usage.get("input_tokens"), usage.get("output_tokens")
    return None, None


class CodexLlmProvider:
    """One structured call per invocation. No tools, no conversation, no retry."""

    name = "codex"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        executable: str | Path | None = None,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    ) -> None:
        self.model = model
        self._executable = find_executable(executable)
        self._timeout = timeout_seconds
        self._reasoning_effort = reasoning_effort

    @property
    def model_options(self) -> dict[str, Any]:
        """The settings this provider will actually send. Stored as provenance.

        Every knob that changes the output has to be reported here, or the
        artifact records a model without recording what the model was told.
        """
        return {"reasoning_effort": self._reasoning_effort, "recorded": "observed"}

    def structured_output(self, prompt: str, schema: dict[str, Any]) -> CodexResponse:
        with tempfile.TemporaryDirectory(prefix="video-library-llm-") as temporary:
            workdir = Path(temporary)
            schema_path = workdir / "schema.json"
            output_path = workdir / "output.json"
            schema_path.write_text(json.dumps(schema), encoding="utf-8")

            command = [
                str(self._executable), "exec",
                "--skip-git-repo-check",
                "--ephemeral",
                "--json",
                "--sandbox", "read-only",
                "-c", "mcp_servers={}",
                "--output-schema", str(schema_path),
                "-o", str(output_path),
                "-",  # the prompt arrives on stdin: a transcript is far too big for argv
            ]
            # Always sent, never omitted. Leaving the flag off does not mean
            # "default" — it means codex reads ~/.codex/config.toml, so the output
            # would depend on a machine-local file we neither control nor record.
            command[-1:-1] = ["-c", f"model_reasoning_effort={self._reasoning_effort}"]
            command[-1:-1] = ["-m", self.model]

            try:
                completed = subprocess.run(
                    command,
                    input=prompt,
                    capture_output=True,
                    text=True,
                    timeout=self._timeout,
                    check=False,
                    cwd=workdir,
                )
            except subprocess.TimeoutExpired as exc:
                raise CodexError(f"codex timed out after {self._timeout}s") from exc

            if completed.returncode != 0:
                raise CodexError(
                    f"codex exited {completed.returncode}: {completed.stderr.strip()[:500]}"
                )
            if not output_path.exists():
                raise CodexError("codex wrote no output file")

            raw = output_path.read_text(encoding="utf-8").strip()
            try:
                output = json.loads(raw)
            except json.JSONDecodeError as exc:
                # The schema was supposed to prevent this. If it happens, say so
                # loudly rather than persisting an artifact we cannot trust.
                raise CodexError(f"codex returned non-JSON despite --output-schema: {raw[:300]}") from exc

            if not isinstance(output, dict):
                raise CodexError(f"expected a JSON object, got {type(output).__name__}")

            input_tokens, output_tokens = _usage(completed.stdout)
            return CodexResponse(
                output=output, input_tokens=input_tokens, output_tokens=output_tokens
            )
