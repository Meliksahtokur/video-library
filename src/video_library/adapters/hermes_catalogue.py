"""The local Ollama Cloud model catalogue that drives Hermes discovery.

The local Hermes install exposes a structured one-shot surface that accepts an
``--model`` argument; we have to keep the list of accepted values in sync with
what Ollama Cloud actually serves. ``HERMES_CATALOGUE_PATH`` points at a JSON
file ``/home/melik/.hermes/ollama_cloud_models_cache.json`` written by an
operator-side refresh step outside this repo. The schema is documented inline
below so the file is portable; we read it deterministically and never touch the
network from a web request.

If the file is missing, unreadable, malformed, or yields an empty list, Hermes
is simply absent from the agent panel — there is no implicit fallback to a
hard-coded model list, because the user-explicit decision to make Hermes
available is what discovery is for.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

LOGGER = logging.getLogger(__name__)

DEFAULT_CATALOGUE_PATH = Path("/home/melik/.hermes/ollama_cloud_models_cache.json")
# A few hundred KB of transcript + a structured prompt is well under a
# megabyte; the structured one-shot surface exposes no max-tokens flag, so the
# caller has to bound input themselves before the subprocess opens its wallet.
# Tunable, not sacred.
MAX_PROMPT_CHARS = 2_000_000


@dataclass(frozen=True, slots=True)
class HermesCatalogue:
    """The list of Ollama Cloud models Hermes may be invoked against."""

    models: tuple[str, ...]
    cached_at: float | None
    path: Path


class HermesCatalogueUnavailable(RuntimeError):
    """The catalogue could not be loaded. Discovery will omit Hermes."""


def load_hermes_catalogue(
    path: Path | str | None = None,
    *,
    reader: Callable[[Path], str] | None = None,
) -> HermesCatalogue | None:
    """Return the catalogue, or ``None`` if it is unavailable.

    A return value of ``None`` is a signal to the registry to omit Hermes
    entirely. The caller never sees a partially-populated spec.
    """
    resolved = Path(path) if path is not None else Path(
        os.environ.get("HERMES_CATALOGUE_PATH", str(DEFAULT_CATALOGUE_PATH))
    )
    read = reader or (lambda p: p.read_text(encoding="utf-8"))
    try:
        raw = read(resolved)
    except FileNotFoundError:
        LOGGER.info("Hermes catalogue not found at %s; omitting Hermes", resolved)
        return None
    except OSError as exc:
        LOGGER.warning("Hermes catalogue at %s unreadable: %s", resolved, exc)
        return None

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        LOGGER.warning("Hermes catalogue at %s is not valid JSON: %s", resolved, exc)
        return None

    if not isinstance(payload, dict):
        LOGGER.warning("Hermes catalogue at %s is not a JSON object", resolved)
        return None

    models_field = payload.get("models")
    if not isinstance(models_field, list):
        LOGGER.warning("Hermes catalogue at %s has no 'models' list", resolved)
        return None

    seen: set[str] = set()
    cleaned: list[str] = []
    for entry in models_field:
        if not isinstance(entry, str) or not entry.strip():
            LOGGER.debug("Hermes catalogue at %s skipped non-string entry", resolved)
            continue
        if entry in seen:
            LOGGER.debug("Hermes catalogue at %s skipped duplicate %r", resolved, entry)
            continue
        seen.add(entry)
        cleaned.append(entry)
    cleaned.sort()

    if not cleaned:
        LOGGER.info("Hermes catalogue at %s is empty; omitting Hermes", resolved)
        return None

    cached_at_raw = payload.get("cached_at")
    cached_at = cached_at_raw if isinstance(cached_at_raw, (int, float)) else None
    return HermesCatalogue(models=tuple(cleaned), cached_at=float(cached_at) if cached_at is not None else None, path=resolved)


def prompt_exceeds_budget(prompt: str) -> bool:
    """Cheap character-length pre-call input guard.

    A tokenizer dependency would be a new project-wide surface; character
    length is good enough to stop a runaway before time and quota are spent.
    The threshold is intentionally generous; tune via ``MAX_PROMPT_CHARS``
    if a richer measurement becomes available.
    """
    return len(prompt) > MAX_PROMPT_CHARS
