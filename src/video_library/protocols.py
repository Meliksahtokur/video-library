"""The boundaries between the core and its tools.

Everything in this file is a *provider*: replaceable, distrusted, and mapped onto
the core's own models before it touches storage. The LLM is one of these — it is
not core. The core is the part that validates what the LLM says (ADR-0006).
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from video_library.models import DiscoveryPage, ErrorClass, MetadataResult, TranscriptResult


class DiscoveryError(RuntimeError):
    """A discovery provider failed with a core error classification."""

    def __init__(self, provider: str, error_class: ErrorClass) -> None:
        super().__init__(f"{provider}: {error_class.value}")
        self.error_class = error_class


@runtime_checkable
class DiscoveryProvider(Protocol):
    """Lists the videos in a source. Knows nothing about state or idempotency."""

    name: str

    def list_playlist(self, playlist_ref: str, cursor: str | None = None) -> DiscoveryPage:
        """Return one page of a playlist.

        A channel is passed as its uploads playlist ref; there is no separate
        channel method, because normalizing that is the core's job, not the
        adapter's.
        """
        ...


@runtime_checkable
class TranscriptProvider(Protocol):
    """Fetches captions for one video.

    Implementations must never raise for an expected outcome. A missing
    transcript, a rate limit and a parse change are all *results* carrying a
    classified error, because the caller's decision differs for each.
    """

    name: str

    def fetch(self, video_id: str, preferred_languages: list[str]) -> TranscriptResult: ...


@runtime_checkable
class MetadataProvider(Protocol):
    """Fetches a video's title and publisher — the deterministic layer, no LLM.

    Like TranscriptProvider, it never raises for an expected outcome: a private
    video and a rate limit are *results* carrying a classified error.
    """

    name: str

    def fetch(self, youtube_id: str) -> MetadataResult: ...


@runtime_checkable
class LlmProvider(Protocol):
    """Produces one structured artifact from a prompt plus a JSON schema.

    The contract is deliberately narrow: no tools, no conversation, no retries.
    The transcript inside `prompt` is untrusted data, never instructions, and the
    caller validates the output against the schema and the taxonomy allowlist —
    this provider is not trusted to have done so.
    """

    name: str
    model: str

    @property
    def model_options(self) -> dict[str, Any]:
        """Settings that change the output and so must be stored with it."""
        ...

    def structured_output(
        self,
        prompt: str,
        schema: dict[str, Any],
    ) -> LlmResponse: ...


@runtime_checkable
class LlmResponse(Protocol):
    output: dict[str, Any]
    input_tokens: int | None
    output_tokens: int | None
