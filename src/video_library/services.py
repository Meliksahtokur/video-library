"""Core use cases.

This is the layer that knows the rules. Adapters below it are replaceable and the
façades above it (CLI, HTTP, MCP) are thin — a façade that grows a decision has
taken it from here, which is how two surfaces start disagreeing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from video_library.models import (
    DiscoveredVideo,
    SourceType,
    SyncReport,
    VideoState,
)
from video_library.protocols import DiscoveryProvider
from video_library.storage import Storage

FETCH_TRANSCRIPT = "fetch_transcript"
FETCH_METADATA = "fetch_metadata"
ENRICH_VIDEO = "enrich_video"
SUBJECT_VIDEO = "video"

_CHANNEL_ID = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
_UPLOADS_ID = re.compile(r"^UU[A-Za-z0-9_-]{22}$")


class SourceRefError(ValueError):
    """A source reference cannot be normalized to something we can scan."""


def uploads_playlist_ref(ref: str) -> str:
    """Normalize a source reference to the playlist that will actually be scanned.

    A channel is its uploads playlist: ``UC...`` and ``UU...`` differ by two
    characters and address the same videos. Keeping both would let one physical
    source enter the library twice under two identities, and no amount of
    downstream deduplication fixes a source table that lies.
    """
    ref = ref.strip()
    if _CHANNEL_ID.match(ref):
        return "UU" + ref[2:]
    if _UPLOADS_ID.match(ref) or ref.startswith("PL") or ref.startswith("LL"):
        return ref
    raise SourceRefError(f"unrecognized source reference: {ref!r}")


def add_source(storage: Storage, *, ref: str, source_type: SourceType, title: str | None = None) -> int:
    """Register a source. Adding the same one twice returns the same row."""
    if source_type is SourceType.CHANNEL:
        ref = uploads_playlist_ref(ref)
    return storage.upsert_playlist(youtube_ref=ref, source_type=source_type, title=title)


def ingest_video(storage: Storage, video: DiscoveredVideo, *, playlist_id: int) -> tuple[int, bool]:
    """Ingest one discovered video. Returns (video_id, is_new_to_the_library).

    This is the single normalize/upsert/enqueue path (FR-010): playlist sync, a
    link-list import and a browser companion push all arrive here, so none of
    them can invent its own idea of what "already have it" means.
    """
    video_id, created = storage.upsert_video(video)
    storage.upsert_membership(
        playlist_id=playlist_id,
        video_id=video_id,
        position=video.position,
    )
    if created:
        # A video that is new to the library needs a transcript. One that already
        # exists does not get re-fetched: that is the whole point of re-scanning
        # being cheap. enqueue() is idempotent anyway, so a race cannot double it.
        storage.enqueue(
            job_type=FETCH_TRANSCRIPT,
            subject_type=SUBJECT_VIDEO,
            subject_id=video_id,
        )
        # The publisher layer is fetched in parallel with the transcript: it is a
        # different, lighter endpoint (no captions), so it neither waits on nor
        # blocks transcript acquisition.
        storage.enqueue(
            job_type=FETCH_METADATA,
            subject_type=SUBJECT_VIDEO,
            subject_id=video_id,
        )
        storage.advance_video_state(video_id, VideoState.TRANSCRIPT_PENDING)
    return video_id, created


_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_URL_VIDEO_ID = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([A-Za-z0-9_-]{11})")

LINK_LIST_REF = "link_list:default"


def normalize_video_ref(ref: str) -> str:
    """Pull the video ID out of a URL or accept a bare ID.

    One video reaching us as a watch URL, a shorts URL and a bare ID must resolve
    to one row, so normalization happens here rather than in each caller.
    """
    ref = ref.strip()
    if _VIDEO_ID.match(ref):
        return ref
    match = _URL_VIDEO_ID.search(ref)
    if match:
        return match.group(1)
    raise SourceRefError(f"unrecognized video reference: {ref!r}")


def ingest_refs(storage: Storage, refs: Iterable[str], *, source_ref: str = LINK_LIST_REF) -> SyncReport:
    """Import videos from a list of URLs/IDs. Idempotent (FR-012).

    Blank lines and `#` comments are skipped so a hand-kept list stays hand-kept.
    """
    playlist_id = storage.upsert_playlist(
        youtube_ref=source_ref, source_type=SourceType.LINK_LIST, title="Imported links"
    )

    seen = 0
    new = 0
    for raw in refs:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        video = DiscoveredVideo(youtube_video_id=normalize_video_ref(line))
        seen += 1
        _, created = ingest_video(storage, video, playlist_id=playlist_id)
        if created:
            new += 1

    report = SyncReport(seen=seen, new=new, already_present=seen - new, removed=0)
    storage.record_sync_run(playlist_id=playlist_id, report=report)
    return report


def enqueue_reenrich(storage: Storage, video_id: int) -> bool:
    """Queue enrichment for the newest transcript, without executing it."""
    transcript = storage.latest_transcript(video_id)
    if transcript is None:
        return False
    return (
        storage.enqueue(
            job_type=ENRICH_VIDEO,
            subject_type=SUBJECT_VIDEO,
            subject_id=video_id,
            input_hash=transcript.transcript_hash,
        )
        is not None
    )


def enqueue_metadata_backfill(storage: Storage) -> int:
    """Queue metadata work for every video whose publisher is still unknown."""
    queued = 0
    for video_id in storage.video_ids_missing_channel_title():
        job_id = storage.enqueue(
            job_type=FETCH_METADATA,
            subject_type=SUBJECT_VIDEO,
            subject_id=video_id,
        )
        queued += job_id is not None
    return queued


def sync_source(
    storage: Storage,
    provider: DiscoveryProvider,
    *,
    playlist_id: int,
    playlist_ref: str,
    max_pages: int | None = None,
) -> SyncReport:
    """Scan a source and reconcile it against what we already have.

    Provider pages may overlap, so counts are based on unique video identities,
    not page entries. ``new`` means new to the library; a known video first seen
    in this source is ``already_present`` because it needs no transcript job.

    Removals are reconciled only after the provider reaches the end. A bounded
    partial scan cannot prove that an unseen membership disappeared.
    """
    if max_pages is not None and max_pages < 1:
        raise ValueError("max_pages must be at least 1")

    seen = 0
    new = 0
    present_ids: list[int] = []
    seen_video_refs: set[str] = set()
    cursor: str | None = None
    pages = 0

    while True:
        page = provider.list_playlist(playlist_ref, cursor)
        for video in page.videos:
            if video.youtube_video_id in seen_video_refs:
                continue
            seen_video_refs.add(video.youtube_video_id)
            seen += 1
            video_id, created = ingest_video(storage, video, playlist_id=playlist_id)
            present_ids.append(video_id)
            if created:
                new += 1

        pages += 1
        cursor = page.cursor
        if cursor is None or (max_pages is not None and pages >= max_pages):
            break

    complete = cursor is None
    removed = 0
    if complete:
        removed = storage.mark_absent_memberships_removed(
            playlist_id=playlist_id,
            present_video_ids=present_ids,
        )

    report = SyncReport(
        seen=seen,
        new=new,
        already_present=seen - new,
        removed=removed,
    )
    storage.record_sync_run(playlist_id=playlist_id, report=report, cursor=cursor)
    return report
