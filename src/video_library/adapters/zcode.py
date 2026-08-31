"""The ZCode CLI adapter — a structured-output LLM provider.

``zcode --prompt=<instruction> --json --no-color --cwd <empty-dir>`` gives
one-turn non-interactive output that satisfies the ``LlmProvider`` contract.
Like ``cmd``, zcode has no native schema-constrained output surface, so the
adapter embeds the schema and prompt directly in the instruction and extracts
JSON from the free-text ``response`` field of its single JSON envelope.

The load-bearing design is the model channel. The zcode headless parser
rejects ``--model`` (it is "Unknown option" despite appearing in ``--help``);
the headless path resolves its model from ``<HOME>/.zcode/cli/config.json``
→ ``model.main``. The adapter therefore runs the subprocess with ``HOME``
pointed at an isolated temp directory containing a derived ``config.json``:
the user's real config minus the ``mcp`` and ``plugins`` keys (they spawn MCP
servers and plugins that triple the input token cost) with ``model.main``
overridden to ``zai/<model>``. The zai provider credentials (apiKey) are
carried over from the real config.

Isolation properties:
- The empty ``--cwd`` workdir keeps the repo's AGENTS.md/MEMORY.md out of the
  context and makes runs deterministic.
- No session resume, no tool access — the prompt and schema are inlined.
- The response envelope (``sessionId``, ``response``, ``usage``,
  ``projection``) is the only trusted surface; a non-idle ``projection.status``
  is a provider error, not a partial result.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

DEFAULT_MODEL = "glm-5.3"
DEFAULT_REASONING_EFFORT = "default"
DEFAULT_TIMEOUT_SECONDS = 1200

# The models the zai provider exposes for this adapter. The CLI itself has no
# model flag, so this tuple is the adapter's own contract with the registry.
ZCODE_MODELS: tuple[str, ...] = ("glm-5.3", "glm-5.3-flash")

# The CLI exposes no reasoning-effort surface; the spec field is nominal and
# always carries this value.
ZCODE_REASONING_EFFORTS: tuple[str, ...] = ("default",)

# Safety limit before spawning a subprocess. Transcripts larger than this
# are rejected rather than sent to a provider that cannot handle them.
MAX_PROMPT_CHARS = 2_000_000

# Where the real zcode CLI keeps its provider credentials and model choice.
DEFAULT_CONFIG_PATH = Path("~/.zcode/cli/config.json").expanduser()

# Top-level keys dropped from the derived isolated config: they spawn MCP
# servers and plugins that triple the input token cost (42k with vs 12k
# without) and add nondeterminism.
_DROPPED_CONFIG_KEYS = ("mcp", "plugins")


class ZcodeError(RuntimeError):
    """The zcode subprocess failed or returned something unusable."""


class ZcodeUsageError(ZcodeError):
    """A configuration or invocation error, raised before any provider contact."""


class ZcodeProviderError(ZcodeError):
    """The provider call failed (network, auth, capacity, timeout)."""


class ZcodeSchemaMismatchError(ZcodeError):
    """The provider returned a body that was neither JSON nor a JSON object."""


@dataclass(frozen=True, slots=True)
class ZcodeResponse:
    output: dict[str, Any]
    input_tokens: int | None
    output_tokens: int | None


def find_executable(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    found = shutil.which("zcode")
    if found is None:
        raise FileNotFoundError("zcode is not on PATH")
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
        raise ZcodeSchemaMismatchError(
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
            raise ZcodeSchemaMismatchError(
                f"markdown-fence content is not valid JSON: {inner[:300]}"
            ) from exc
        if isinstance(result, dict):
            return result
        raise ZcodeSchemaMismatchError(
            f"expected a JSON object inside markdown fence, got {type(result).__name__}"
        )

    raise ZcodeSchemaMismatchError(
        f"zcode returned non-JSON: {stripped[:300]}"
    )


def _load_user_config(config_path: Path) -> dict[str, Any]:
    """Read and validate the user's real zcode config.

    The zai provider credentials must exist there — this adapter never writes
    or accepts an API key of its own; it inherits the logged-in session.
    """
    if not config_path.is_file():
        raise ZcodeUsageError(
            f"zcode config not found at {config_path}; run `zcode login` "
            "or configure ~/.zcode/cli/config.json"
        )
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise ZcodeUsageError(
            f"zcode config at {config_path} is not readable JSON: {exc}; "
            "run `zcode login` or fix ~/.zcode/cli/config.json"
        ) from exc
    if not isinstance(config, dict):
        raise ZcodeUsageError(
            f"zcode config at {config_path} is not a JSON object; "
            "run `zcode login` or fix ~/.zcode/cli/config.json"
        )
    provider = config.get("provider")
    zai = provider.get("zai") if isinstance(provider, dict) else None
    options = zai.get("options") if isinstance(zai, dict) else None
    api_key = options.get("apiKey") if isinstance(options, dict) else None
    if not isinstance(api_key, str) or not api_key:
        raise ZcodeUsageError(
            "zcode config has no provider.zai.options.apiKey; "
            "run `zcode login` or configure ~/.zcode/cli/config.json"
        )
    return config


def _derive_isolated_config(user_config: dict[str, Any], model: str) -> dict[str, Any]:
    """Build the config written into the isolated HOME.

    Drops ``mcp``/``plugins`` (cost and nondeterminism) and pins
    ``model.main`` to ``zai/<model>``. An existing ``model.lite`` is
    preserved; otherwise it defaults to the flash model.
    """
    derived = {
        key: value
        for key, value in user_config.items()
        if key not in _DROPPED_CONFIG_KEYS
    }
    existing_model = derived.get("model") if isinstance(derived.get("model"), dict) else {}
    lite = existing_model.get("lite", "zai/glm-5.3-flash")
    derived["model"] = {"main": f"zai/{model}", "lite": lite}
    return derived


class _Runner(Protocol):
    """A subprocess seam so unit tests can drive the adapter without the real CLI."""

    def __call__(
        self,
        command: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        timeout: int,
        capture_output: bool,
        text: bool,
    ) -> subprocess.CompletedProcess[str]: ...


def _default_runner(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: int,
    capture_output: bool,
    text: bool,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        timeout=timeout,
        capture_output=capture_output,
        text=text,
        check=False,
    )


class ZcodeLlmProvider:
    """One structured call per invocation. No tools, no conversation, no retry."""

    name = "zcode"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        executable: str | Path | None = None,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
        runner: _Runner | None = None,
        config_path: str | Path | None = None,
    ) -> None:
        self.model = model
        self._executable = find_executable(executable)
        self._timeout = timeout_seconds
        self._reasoning_effort = reasoning_effort
        self._runner: _Runner = runner or _default_runner
        self._config_path = (
            Path(config_path).expanduser() if config_path is not None else DEFAULT_CONFIG_PATH
        )

    @property
    def model_options(self) -> dict[str, Any]:
        """The settings this provider will actually send. Stored as provenance.

        ``provider`` is recorded here too so the artifact distinguishes a
        zcode result from the other adapters without an extra DB column.
        """
        return {
            "reasoning_effort": self._reasoning_effort,
            "provider": "zai",
            "recorded": "observed",
        }

    def structured_output(self, prompt: str, schema: dict[str, Any]) -> ZcodeResponse:
        if len(prompt) > MAX_PROMPT_CHARS:
            raise ZcodeUsageError(
                f"prompt exceeds the pre-call input guard "
                f"({len(prompt)} > {MAX_PROMPT_CHARS} chars)"
            )

        # Read the user's real config before touching any temp state so a
        # missing login surfaces as a usage error with no subprocess spawned.
        user_config = _load_user_config(self._config_path)

        instruction = (
            "Produce a single JSON object matching this schema:\n\n"
            f"{json.dumps(schema)}\n\n"
            "--- PROMPT ---\n"
            f"{prompt}\n"
            "--- END ---\n\n"
            "Output ONLY the JSON object. No markdown fences, no commentary."
        )

        # Two temp dirs per call: an isolated HOME carrying the derived
        # config (the model channel), and an empty workdir for --cwd so the
        # repo's instruction files stay out of the context.
        with (
            tempfile.TemporaryDirectory(prefix="video-library-zcode-home-") as home_dir,
            tempfile.TemporaryDirectory(prefix="video-library-zcode-cwd-") as work_dir,
        ):
            isolated_home = Path(home_dir)
            workdir = Path(work_dir)
            config_dir = isolated_home / ".zcode" / "cli"
            config_dir.mkdir(parents=True, exist_ok=True)
            (config_dir / "config.json").write_text(
                json.dumps(_derive_isolated_config(user_config, self.model)),
                encoding="utf-8",
            )

            command = [
                str(self._executable),
                f"--prompt={instruction}",
                "--json",
                "--no-color",
                "--cwd", str(workdir),
            ]
            env = {**os.environ, "HOME": str(isolated_home)}

            try:
                completed = self._runner(
                    command,
                    cwd=workdir,
                    env=env,
                    timeout=self._timeout,
                    capture_output=True,
                    text=True,
                )
            except subprocess.TimeoutExpired as exc:
                raise ZcodeProviderError(
                    f"zcode timed out after {self._timeout}s"
                ) from exc
            except OSError as exc:
                raise ZcodeProviderError(
                    f"zcode failed to start: {exc}"
                ) from exc

        return self._interpret(completed)

    @staticmethod
    def _interpret(completed: subprocess.CompletedProcess[str]) -> ZcodeResponse:
        if completed.returncode != 0:
            # The failure contract is rc=1, empty stdout, stderr carrying the
            # provider error (e.g. ProviderBusinessError for a bad model).
            stderr = (completed.stderr or "").strip() or "no stderr"
            raise ZcodeProviderError(
                f"zcode exited {completed.returncode}: {stderr[:300]}"
            )

        stdout = (completed.stdout or "").strip()
        if not stdout:
            raise ZcodeProviderError(
                "zcode exited 0 but stdout was empty (malformed envelope)"
            )
        try:
            envelope = json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise ZcodeProviderError(
                f"zcode stdout is not a JSON envelope: {stdout[:300]}"
            ) from exc
        if not isinstance(envelope, dict):
            raise ZcodeProviderError(
                f"zcode envelope is not a JSON object: {stdout[:300]}"
            )

        projection = envelope.get("projection")
        status = projection.get("status") if isinstance(projection, dict) else None
        if status != "idle":
            raise ZcodeProviderError(
                f"zcode projection status is {status!r}, not 'idle'"
            )

        response_text = envelope.get("response")
        if not isinstance(response_text, str):
            raise ZcodeProviderError(
                "zcode envelope has no string 'response' field"
            )
        output = _extract_json(response_text)

        usage = envelope.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        return ZcodeResponse(
            output=output,
            input_tokens=usage.get("inputTokens"),
            output_tokens=usage.get("outputTokens"),
        )
