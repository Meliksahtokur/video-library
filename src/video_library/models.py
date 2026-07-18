"""Domain models.

These are the shapes the core owns. No provider's payload — not a yt-dlp info
dict, not a hosted vendor's JSON — reaches storage without being mapped onto one
of these first (ADR-0006: tools are replaceable, the core is not).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

_WHITESPACE = re.compile(r"\s+")


class SourceType(StrEnum):
    PLAYLIST = "playlist"
    CHANNEL = "channel"
    LINK_LIST = "link_list"


class IngestInputKind(StrEnum):
    VIDEO = "video"
    PLAYLIST = "playlist"
    CHANNEL = "channel"
    LINK_LIST = "link_list"


class VideoState(StrEnum):
    DISCOVERED = "discovered"
    TRANSCRIPT_PENDING = "transcript_pending"
    TRANSCRIPT_READY = "transcript_ready"
    NEEDS_TRANSCRIPT = "needs_transcript"
    ENRICHMENT_PENDING = "enrichment_pending"
    COMPLETE = "complete"
    FAILED_TERMINAL = "failed_terminal"


# The legal moves in architecture.md §3. A transition that is not listed here is a
# bug, not an unusual state: it means some code path invented a shortcut, and the
# damage (a `complete` video reset to `discovered`, losing its artifact link) is
# not visible until someone reads the library.
VIDEO_TRANSITIONS: dict[VideoState, frozenset[VideoState]] = {
    VideoState.DISCOVERED: frozenset({VideoState.TRANSCRIPT_PENDING}),
    VideoState.TRANSCRIPT_PENDING: frozenset(
        {
            VideoState.TRANSCRIPT_READY,
            VideoState.NEEDS_TRANSCRIPT,
            VideoState.FAILED_TERMINAL,
        }
    ),
    VideoState.TRANSCRIPT_READY: frozenset({VideoState.ENRICHMENT_PENDING}),
    # Manual import or an opt-in ASR run can rescue a video the chain gave up on.
    VideoState.NEEDS_TRANSCRIPT: frozenset(
        {VideoState.TRANSCRIPT_PENDING, VideoState.TRANSCRIPT_READY}
    ),
    VideoState.ENRICHMENT_PENDING: frozenset(
        {VideoState.COMPLETE, VideoState.FAILED_TERMINAL}
    ),
    # A new transcript for an already-summarized video re-opens it. Nothing else does.
    VideoState.COMPLETE: frozenset({VideoState.TRANSCRIPT_PENDING}),
    VideoState.FAILED_TERMINAL: frozenset({VideoState.TRANSCRIPT_PENDING}),
}


class IllegalTransition(ValueError):
    """A video state change that the state machine does not allow."""


def check_video_transition(current: VideoState, target: VideoState) -> None:
    """Refuse a move the machine forbids. Staying put is not a move.

    Re-asserting the state a video is already in is a no-op, and every caller
    that can run twice needs it to be: an enrichment cache hit re-asserts
    `complete`, and a retry re-asserts `transcript_pending`. Listing those as
    explicit self-loops meant each one had to be predicted in advance, and the
    one that was missed crashed the cheapest path in the system.
    """
    if current is target:
        return

    allowed = VIDEO_TRANSITIONS[current]
    if target not in allowed:
        allowed_names = ", ".join(sorted(state.value for state in allowed)) or "nothing"
        raise IllegalTransition(
            f"a video cannot go from {current.value} to {target.value}; "
            f"from {current.value} it may only go to: {allowed_names}"
        )


class MembershipState(StrEnum):
    PRESENT = "present"
    REMOVED = "removed"


class TranscriptStatus(StrEnum):
    FOUND = "found"
    NOT_FOUND = "not_found"
    RETRYABLE_ERROR = "retryable_error"
    TERMINAL_ERROR = "terminal_error"


class ErrorClass(StrEnum):
    """The shared error taxonomy every adapter maps its exceptions onto.

    A provider's own exception type never escapes its adapter. `not_found` and a
    transient failure are different answers and must never collapse into one.
    """

    RATE_LIMITED = "rate_limited"
    BLOCKED = "blocked"
    AUTH_REQUIRED = "auth_required"
    NOT_AVAILABLE = "not_available"
    PARSE_CHANGED = "parse_changed"
    NETWORK = "network"
    UNKNOWN = "unknown"


class JobState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DEFERRED = "deferred"


class TaxonomyAxis(StrEnum):
    TOPIC = "topic"
    CONTENT_TYPE = "content_type"
    LEVEL = "level"
    PURPOSE = "purpose"
    LANGUAGE = "language"


@dataclass(frozen=True, slots=True)
class Segment:
    """One timestamped transcript segment. Timestamps are preserved verbatim."""

    start_ms: int
    duration_ms: int
    text: str

    def __post_init__(self) -> None:
        if self.start_ms < 0:
            raise ValueError(f"start_ms must be >= 0, got {self.start_ms}")
        if self.duration_ms < 0:
            raise ValueError(f"duration_ms must be >= 0, got {self.duration_ms}")

    @property
    def end_ms(self) -> int:
        return self.start_ms + self.duration_ms

    def as_dict(self) -> dict[str, Any]:
        return {"start_ms": self.start_ms, "duration_ms": self.duration_ms, "text": self.text}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Segment:
        return cls(
            start_ms=int(raw["start_ms"]),
            duration_ms=int(raw["duration_ms"]),
            text=str(raw["text"]),
        )


def normalize_text(text: str) -> str:
    """Normalize transcript text for hashing.

    The hash decides whether the LLM runs again (FR-005), so it must be stable
    against differences that do not change meaning: Unicode form, whitespace
    runs, and leading/trailing space. It must NOT be stable against wording — a
    re-transcription that says something different is a different transcript.
    """
    normalized = unicodedata.normalize("NFC", text)
    return _WHITESPACE.sub(" ", normalized).strip()


def transcript_hash(segments: list[Segment]) -> str:
    """Hash the normalized concatenation of a transcript's segments.

    Segment boundaries are deliberately excluded: the same words split into
    different chunks by two providers mean the same thing and must not cause a
    second LLM call.
    """
    joined = normalize_text(" ".join(segment.text for segment in segments))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def normalize_name(name: str) -> str:
    """Fold a proposed taxonomy name to its dedup key.

    Case and whitespace variants of the same proposal must merge into one review
    row, so 30 videos cannot queue 30 copies of the same idea.
    """
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFC", name)).strip().casefold()


@dataclass(frozen=True, slots=True)
class TranscriptResult:
    """What a TranscriptProvider returns. Never a provider-native payload."""

    status: TranscriptStatus
    provider: str
    provider_version: str | None = None
    language: str | None = None
    is_generated: bool | None = None
    segments: list[Segment] = field(default_factory=list)
    error_class: ErrorClass | None = None
    error_summary: str | None = None
    provider_metadata: dict[str, Any] = field(default_factory=dict)
    retrieved_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.status is TranscriptStatus.FOUND:
            if not self.segments:
                raise ValueError("a found transcript must carry segments")
            if self.language is None or self.is_generated is None:
                raise ValueError("a found transcript must carry language and is_generated")
        elif self.segments:
            raise ValueError(f"{self.status} must not carry segments")

        # A failure without a classified cause is how a block gets retried into a
        # ban, so refuse to construct one.
        if self.status in (TranscriptStatus.RETRYABLE_ERROR, TranscriptStatus.TERMINAL_ERROR):
            if self.error_class is None:
                raise ValueError(f"{self.status} must carry an error_class")

    @property
    def transcript_hash(self) -> str | None:
        if self.status is not TranscriptStatus.FOUND:
            return None
        return transcript_hash(self.segments)

    @property
    def character_count(self) -> int:
        return sum(len(segment.text) for segment in self.segments)


@dataclass(frozen=True, slots=True)
class VideoMetadata:
    """The deterministic publisher layer for one video (taxonomy.md §0).

    No LLM: title and publisher identity come straight from video metadata.
    `channel_id` is a stable publisher key parsed from the channel URL — a `UC…`
    id when the source gives one, otherwise the `@handle`.
    """

    title: str
    channel_title: str | None = None
    channel_id: str | None = None
    channel_url: str | None = None


@dataclass(frozen=True, slots=True)
class MetadataResult:
    """What a MetadataProvider returns. `status` reuses TranscriptStatus as the
    generic fetch outcome (found / not_found / retryable / terminal)."""

    status: TranscriptStatus
    provider: str
    metadata: VideoMetadata | None = None
    error_class: ErrorClass | None = None
    error_summary: str | None = None

    def __post_init__(self) -> None:
        if self.status is TranscriptStatus.FOUND and self.metadata is None:
            raise ValueError("a found metadata result must carry metadata")
        if self.status in (TranscriptStatus.RETRYABLE_ERROR, TranscriptStatus.TERMINAL_ERROR):
            if self.error_class is None:
                raise ValueError(f"{self.status} must carry an error_class")


@dataclass(frozen=True, slots=True)
class DiscoveredVideo:
    youtube_video_id: str
    title: str | None = None
    channel_id: str | None = None
    channel_title: str | None = None
    published_at: datetime | None = None
    duration_ms: int | None = None
    position: int | None = None


@dataclass(frozen=True, slots=True)
class DiscoveryPage:
    videos: list[DiscoveredVideo]
    cursor: str | None = None

    @property
    def has_more(self) -> bool:
        return self.cursor is not None


@dataclass(frozen=True, slots=True)
class SyncReport:
    """Deterministic source-sync counts.

    ``seen`` counts unique video identities returned by the provider in this
    invocation. ``new`` is the subset inserted into the library for the first
    time; ``already_present`` is the subset whose identity already existed,
    even when this is its first membership in the source. ``removed`` counts
    memberships changed from present to removed after a complete scan.
    """

    seen: int = 0
    new: int = 0
    already_present: int = 0
    removed: int = 0

    def __post_init__(self) -> None:
        counts = (self.seen, self.new, self.already_present, self.removed)
        if any(count < 0 for count in counts):
            raise ValueError("sync report counts must be non-negative")
        if self.seen != self.new + self.already_present:
            raise ValueError("seen must equal new plus already_present")


@dataclass(frozen=True, slots=True)
class RerunRequest:
    """A deterministic request result for the UI and future job runners.

    ``queued`` distinguishes a new request from an existing active job. The
    latter is still a successful idempotent rerun request, never a reason to
    force a second job around cooldown or lease protection.
    """

    target_type: str
    target_id: int
    submission_id: int
    queued: bool
    status: str
