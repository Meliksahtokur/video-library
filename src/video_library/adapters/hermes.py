"""The Hermes CLI adapter — a structured-output LLM provider.

Hermes is the second LLM tool that this engine can drive. It exposes a
non-interactive, schema-constrained, single-call surface (``--json-schema``) that
satisfies the ``LlmProvider`` contract directly, with three load-bearing
properties the rest of this module enforces:

- the provider is pinned to Hermes's authenticated ``ollama-cloud`` endpoint
  on every call; no default-provider resolution from the user's local config
  is allowed to leak in;
- the prompt is delivered off-argv (a transcript is far too large for argv);
- the subprocess runs with no agent scaffolding — no MCP servers, no skills,
  no shell, no session resume, no tool calls back to the model.

The cost of that discipline is paid in explicit flags below; the payoff is
that a transcript (untrusted data, ``security-and-privacy.md``) cannot trigger
tool execution or session state.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from video_library.adapters.hermes_catalogue import MAX_PROMPT_CHARS, prompt_exceeds_budget

LOGGER = logging.getLogger(__name__)

# Ollama Cloud is the only provider Hermes is allowed to use from this
# adapter. The flag is sent explicitly because omitting it makes Hermes
# resolve from ``~/.hermes/config.yaml`` — a file we neither control nor
# record.
HERMES_PINNED_PROVIDER = "ollama-cloud"

# Hermes exposes a documented per-invocation reasoning flag. The choices
# are constrained by the upstream tool; if Hermes ever expands the set, the
# tuple below is the only thing this adapter accepts.
HERMES_REASONING_EFFORTS: tuple[str, ...] = ("low", "medium", "high")
HERMES_DEFAULT_REASONING_EFFORT = "high"

# Hermes has no documented per-call ``--max-tokens`` flag on the structured
# one-shot surface, so the wall-clock deadline is the only enforced budget
# on a per-call basis. One hour is generous on purpose — it must never
# interrupt a legitimate summarization, while a real hang still trips it.
HERMES_DEFAULT_TIMEOUT_SECONDS = 3600

# The subprocess hard kill is ``--oneshot-timeout + SMALL_GRACE_SECONDS``;
# ``subprocess.run`` should be slightly more patient than Hermes's own
# deadline so the subprocess can write a coherent error before we tear it
# down.
_SUBPROCESS_GRACE_SECONDS = 5


class HermesError(RuntimeError):
    """The Hermes subprocess failed or returned something unusable."""


class HermesUsageError(HermesError):
    """A configuration or invocation error, raised before any provider contact."""


class HermesProviderError(HermesError):
    """The provider call failed (network, auth, capacity, timeout)."""


class HermesSchemaMismatchError(HermesError):
    """The provider returned a body that was neither JSON nor a JSON object."""


class HermesResponseInvalidError(HermesError):
    """The provider returned a JSON object that did not satisfy the schema."""


@dataclass(frozen=True, slots=True)
class HermesResponse:
    output: dict[str, Any]
    input_tokens: int | None
    output_tokens: int | None


def find_executable(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    found = shutil.which("hermes")
    if found is None:
        raise FileNotFoundError("hermes is not on PATH")
    return Path(found)


class _Runner(Protocol):
    """A subprocess seam so unit tests can drive the adapter without the real CLI."""

    def __call__(
        self,
        command: list[str],
        *,
        input: str,
        timeout: float,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]: ...


def _default_runner(
    command: list[str], *, input: str, timeout: float, cwd: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        input=input,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        cwd=cwd,
    )


class HermesLlmProvider:
    """One structured call per invocation. No tools, no conversation, no retry.

    The structured one-shot surface has no documented retry story: the
    contract is one HTTP call, one response. A real failure is surfaced as a
    nonzero exit and an empty stdout, both of which this adapter maps onto
    a distinct exception class so the worker can record an accurate
    ``error_class`` for the artifact.
    """

    name = "hermes"

    def __init__(
        self,
        model: str,
        *,
        executable: str | Path | None = None,
        timeout_seconds: int = HERMES_DEFAULT_TIMEOUT_SECONDS,
        reasoning_effort: str = HERMES_DEFAULT_REASONING_EFFORT,
        runner: _Runner | None = None,
    ) -> None:
        if reasoning_effort not in HERMES_REASONING_EFFORTS:
            raise HermesUsageError(
                f"hermes reasoning effort must be one of "
                f"{HERMES_REASONING_EFFORTS!r}; got {reasoning_effort!r}"
            )
        if timeout_seconds <= 0:
            raise HermesUsageError("timeout_seconds must be positive")
        self.model = model
        self._executable = find_executable(executable)
        self._timeout = timeout_seconds
        self._reasoning_effort = reasoning_effort
        self._runner: _Runner = runner or _default_runner

    @property
    def model_options(self) -> dict[str, Any]:
        """The settings this provider will actually send. Stored as provenance.

        ``provider`` is recorded here too so the artifact distinguishes a
        Hermes result from a Codex result without an extra DB column.
        """
        return {
            "provider": HERMES_PINNED_PROVIDER,
            "reasoning_effort": self._reasoning_effort,
        }

    def structured_output(
        self, prompt: str, schema: dict[str, Any]
    ) -> HermesResponse:
        if prompt_exceeds_budget(prompt):
            # Refuse before spawning a subprocess. The wall-clock ceiling
            # cannot catch a prompt that would have taken an hour to
            # answer; rejecting here is the cheaper enforcement point.
            raise HermesUsageError(
                f"prompt exceeds the pre-call input guard "
                f"({len(prompt)} > {MAX_PROMPT_CHARS} chars)"
            )
        with tempfile.TemporaryDirectory(prefix="video-library-llm-") as temporary:
            workdir = Path(temporary)
            schema_path = workdir / "schema.json"
            prompt_path = workdir / "prompt.txt"
            schema_path.write_text(json.dumps(schema), encoding="utf-8")
            prompt_path.write_text(prompt, encoding="utf-8")

            command = [
                str(self._executable),
                "--json-schema", str(schema_path),
                "--prompt-file", str(prompt_path),
                "--no-tools",
                # Always sent, never omitted. Omitting does not mean
                # "default"; it means Hermes resolves from
                # ``~/.hermes/config.yaml``, a file we neither control
                # nor record.
                "--provider", HERMES_PINNED_PROVIDER,
                "--model", self.model,
                "--reasoning-effort", self._reasoning_effort,
                "--oneshot-timeout", str(self._timeout),
            ]

            try:
                completed = self._runner(
                    command,
                    input="",
                    timeout=self._timeout + _SUBPROCESS_GRACE_SECONDS,
                    cwd=workdir,
                )
            except subprocess.TimeoutExpired as exc:
                raise HermesProviderError(
                    f"hermes timed out after {self._timeout}s"
                ) from exc
            except OSError as exc:
                raise HermesProviderError(
                    f"hermes failed to start: {exc}"
                ) from exc

            return _interpret_result(completed)


def _interpret_result(
    completed: subprocess.CompletedProcess[str],
) -> HermesResponse:
    stdout = completed.stdout or ""
    stderr = completed.stderr or ""
    code = completed.returncode

    if code == 0:
        raw = stdout.strip()
        if not raw:
            raise HermesSchemaMismatchError(
                "hermes exited 0 but stdout was empty (contract violation)"
            )
        try:
            output = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HermesSchemaMismatchError(
                f"hermes returned non-JSON despite --json-schema: {raw[:300]}"
            ) from exc
        if not isinstance(output, dict):
            raise HermesSchemaMismatchError(
                f"expected a JSON object, got {type(output).__name__}"
            )
        return HermesResponse(
            output=output,
            input_tokens=None,
            output_tokens=None,
        )

    # Nonzero: the structured one-shot contract is "empty stdout on every
    # failure path", so we do not trust stdout for diagnostics. We do read
    # stderr but only to surface a concise one-line summary, never the
    # whole provider response.
    if stdout.strip():
        LOGGER.warning(
            "hermes exited %s with non-empty stdout (expected empty on failure): %s",
            code,
            stdout[:200],
        )

    if code == 2:
        # 2 = usage/validation error, no provider contact. Almost always
        # an adapter bug (e.g. schema was wrong, --oneshot-timeout wasn't
        # a number). Surface loudly so the operator notices.
        raise HermesUsageError(
            f"hermes usage error (exit 2): {stderr.strip()[:500] or 'no stderr'}"
        )
    if code == 3:
        raise HermesProviderError(
            f"hermes provider call failed (exit 3): {stderr.strip()[:500] or 'no stderr'}"
        )
    if code == 4:
        raise HermesSchemaMismatchError(
            f"hermes returned non-JSON (exit 4): {stderr.strip()[:500] or 'no stderr'}"
        )
    if code == 5:
        raise HermesResponseInvalidError(
            f"hermes response failed schema validation (exit 5): "
            f"{stderr.strip()[:500] or 'no stderr'}"
        )
    raise HermesError(
        f"hermes exited {code}: {stderr.strip()[:500] or 'no stderr'}"
    )
