"""The available LLM agents and pure selection policy."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, replace
from typing import Callable

from video_library.adapters.cmd import (
    CMD_REASONING_EFFORTS,
    DEFAULT_MODEL as CMD_DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT as CMD_DEFAULT_REASONING_EFFORT,
    CmdLlmProvider,
)
from video_library.adapters.codex import (
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    CodexLlmProvider,
)
from video_library.adapters.hermes import (
    HERMES_DEFAULT_REASONING_EFFORT,
    HERMES_REASONING_EFFORTS,
    HermesLlmProvider,
)
from video_library.adapters.hermes_catalogue import load_hermes_catalogue
from video_library.adapters.zcode import (
    DEFAULT_MODEL as ZCODE_DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT as ZCODE_DEFAULT_REASONING_EFFORT,
    ZCODE_MODELS,
    ZCODE_REASONING_EFFORTS,
    ZcodeLlmProvider,
)
from video_library.protocols import LlmProvider

LOGGER = logging.getLogger(__name__)
CODEX_MODELS = ("gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna")
REASONING_EFFORTS = ("minimal", "low", "medium", "high")


@dataclass(frozen=True, slots=True)
class AgentSpec:
    name: str
    binary: str
    models: tuple[str, ...]
    default_model: str
    reasoning_efforts: tuple[str, ...]
    default_reasoning_effort: str
    factory: Callable[..., LlmProvider]


CODEX_SPEC = AgentSpec(
    name="codex",
    binary="codex",
    models=CODEX_MODELS,
    default_model=DEFAULT_MODEL,
    reasoning_efforts=REASONING_EFFORTS,
    default_reasoning_effort=DEFAULT_REASONING_EFFORT,
    factory=lambda *, model, reasoning_effort, timeout_seconds: CodexLlmProvider(
        model=model, reasoning_effort=reasoning_effort, timeout_seconds=timeout_seconds
    ),
)
AGENT_SPECS = {CODEX_SPEC.name: CODEX_SPEC}
DEFAULT_AGENT = "codex"

CMD_MODELS = ("deepseek-v4-flash", "deepseek-v4-pro")

CMD_SPEC = AgentSpec(
    name="cmd",
    binary="cmd",
    models=CMD_MODELS,
    default_model=CMD_DEFAULT_MODEL,
    reasoning_efforts=CMD_REASONING_EFFORTS,
    default_reasoning_effort=CMD_DEFAULT_REASONING_EFFORT,
    factory=lambda *, model, reasoning_effort, timeout_seconds: CmdLlmProvider(
        model=model, reasoning_effort=reasoning_effort, timeout_seconds=timeout_seconds
    ),
)
AGENT_SPECS[CMD_SPEC.name] = CMD_SPEC

ZCODE_SPEC = AgentSpec(
    name="zcode",
    binary="zcode",
    models=ZCODE_MODELS,
    default_model=ZCODE_DEFAULT_MODEL,
    reasoning_efforts=ZCODE_REASONING_EFFORTS,
    default_reasoning_effort=ZCODE_DEFAULT_REASONING_EFFORT,
    factory=lambda *, model, reasoning_effort, timeout_seconds: ZcodeLlmProvider(
        model=model, reasoning_effort=reasoning_effort, timeout_seconds=timeout_seconds
    ),
)
AGENT_SPECS[ZCODE_SPEC.name] = ZCODE_SPEC


# Hermes is a special case: the static parts are kept at import time but the
# ``models`` tuple must come from the local Ollama Cloud catalogue, which is
# read at *discovery* time. Reading the catalogue at import time would make
# module load depend on a machine-local file; reading it in
# ``discover_agents`` keeps the import clean and the test seam explicit.
HERMES_SPEC_TEMPLATE = AgentSpec(
    name="hermes",
    binary="hermes",
    models=(),  # populated at discovery time from the local Ollama Cloud catalogue
    default_model="",  # selected at discovery; never used while models is empty
    reasoning_efforts=HERMES_REASONING_EFFORTS,
    default_reasoning_effort=HERMES_DEFAULT_REASONING_EFFORT,
    factory=lambda *, model, reasoning_effort, timeout_seconds: HermesLlmProvider(
        model=model,
        reasoning_effort=reasoning_effort,
        timeout_seconds=timeout_seconds,
    ),
)


def _hermes_spec_with_catalogue() -> AgentSpec | None:
    """Build a Hermes AgentSpec with the local Ollama Cloud catalogue, or
    return ``None`` if the binary is missing or the catalogue is unavailable.

    The two reasons for absence are kept separate inside the function so a
    operator-facing log line can distinguish "you haven't installed Hermes"
    from "Hermes is installed but its local cache is stale" — the panel
    behavior is the same (Hermes simply absent) but the fix differs.
    """
    if shutil.which(HERMES_SPEC_TEMPLATE.binary) is None:
        return None
    catalogue = load_hermes_catalogue()
    if catalogue is None:
        return None
    if not catalogue.models:
        return None
    return replace(
        HERMES_SPEC_TEMPLATE,
        models=catalogue.models,
        default_model=catalogue.models[0],
    )


def discover_agents() -> dict[str, AgentSpec]:
    """Return adapters whose required local CLI is available now."""
    discovered = {
        name: spec for name, spec in AGENT_SPECS.items() if shutil.which(spec.binary)
    }
    hermes = _hermes_spec_with_catalogue()
    if hermes is not None:
        discovered[hermes.name] = hermes
    return discovered


def resolve_llm_selection(
    settings: dict[str, str],
    *,
    cli_agent: str | None = None,
    cli_model: str | None = None,
    cli_effort: str | None = None,
) -> tuple[AgentSpec, str, str]:
    """Resolve explicit flags, persisted choices, and safe defaults in that order."""
    discovered = discover_agents()
    if not discovered:
        raise FileNotFoundError("no configured agent CLI is on PATH")

    requested_agent = cli_agent or settings.get("llm.agent") or DEFAULT_AGENT
    spec = discovered.get(requested_agent)
    if spec is None:
        fallback = discovered.get(DEFAULT_AGENT) or next(iter(discovered.values()))
        LOGGER.warning("LLM agent %r is unavailable; using %s", requested_agent, fallback.name)
        spec = fallback

    requested_model = cli_model or settings.get("llm.model") or spec.default_model
    if requested_model not in spec.models:
        LOGGER.warning("LLM model %r is invalid for %s; using %s", requested_model, spec.name, spec.default_model)
        requested_model = spec.default_model

    requested_effort = cli_effort or settings.get("llm.reasoning_effort") or spec.default_reasoning_effort
    if requested_effort not in spec.reasoning_efforts:
        LOGGER.warning("LLM reasoning effort %r is invalid for %s; using %s", requested_effort, spec.name, spec.default_reasoning_effort)
        requested_effort = spec.default_reasoning_effort
    return spec, requested_model, requested_effort
