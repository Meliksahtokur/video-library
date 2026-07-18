"""Core use cases.

This is the layer that knows the rules. Adapters below it are replaceable and the
façades above it (CLI, HTTP, MCP) are thin — a façade that grows a decision has
taken it from here, which is how two surfaces start disagreeing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import parse_qs, unquote, urlsplit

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
SYNC_SOURCE = "sync_source"
SUBJECT_VIDEO = "video"
SUBJECT_PLAYLIST = "playlist"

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
_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
_SHORT_YOUTUBE_HOSTS = {"youtu.be", "www.youtu.be"}
_PLAYLIST_ID = re.compile(r"^(?:PL|UU|LL|RD|OLAK5uy_)[A-Za-z0-9_-]{8,}$")

LINK_LIST_REF = "link_list:default"


def normalize_video_ref(ref: str) -> str:
    """Pull the video ID out of a URL or accept a bare ID.

    One video reaching us as a watch URL, a shorts URL and a bare ID must resolve
    to one row, so normalization happens here rather than in each caller.
    """
    ref = ref.strip().removeprefix("<").removesuffix(">")
    if _VIDEO_ID.match(ref):
        return ref

    candidate = ref
    if "://" not in candidate:
        candidate = f"https://{candidate}"
    parsed = urlsplit(candidate)
    host = (parsed.hostname or "").lower().rstrip(".")
    video_id: str | None = None

    if host in _SHORT_YOUTUBE_HOSTS:
        video_id = parsed.path.strip("/").split("/", 1)[0]
    elif host in _YOUTUBE_HOSTS:
        path_parts = [unquote(part) for part in parsed.path.split("/") if part]
        query = parse_qs(parsed.query)
        if path_parts == ["watch"]:
            video_id = query.get("v", [None])[0]
        elif len(path_parts) >= 2 and path_parts[0] in {"embed", "live", "shorts", "v"}:
            video_id = path_parts[1]
        elif path_parts == ["attribution_link"]:
            nested = query.get("u", [None])[0]
            if nested:
                nested_query = parse_qs(urlsplit(unquote(nested)).query)
                video_id = nested_query.get("v", [None])[0]

    if video_id and _VIDEO_ID.fullmatch(video_id):
        return video_id

    raise SourceRefError(
        f"Could not recognize {ref!r}. Paste an individual YouTube video URL "
        "(watch, youtu.be, Shorts, Live, or embed) or its 11-character video ID. "
        "Playlist and channel URLs are not supported here."
    )


def normalize_playlist_ref(ref: str) -> str:
    """Accept a public YouTube playlist URL or its playlist ID."""
    ref = ref.strip().removeprefix("<").removesuffix(">")
    if _PLAYLIST_ID.fullmatch(ref):
        return ref

    candidate = ref if "://" in ref else f"https://{ref}"
    parsed = urlsplit(candidate)
    host = (parsed.hostname or "").lower().rstrip(".")
    if host in _YOUTUBE_HOSTS:
        playlist_ref = parse_qs(parsed.query).get("list", [None])[0]
        if playlist_ref and _PLAYLIST_ID.fullmatch(playlist_ref):
            return playlist_ref
    raise SourceRefError(f"Could not recognize {ref!r} as a public YouTube playlist URL or ID.")


def partition_ingest_refs(refs: Iterable[str]) -> tuple[list[str], list[str]]:
    """Validate and split mixed video/playlist input before any database write."""
    video_refs: list[str] = []
    playlist_refs: list[str] = []
    for raw in refs:
        ref = raw.strip()
        if not ref or ref.startswith("#"):
            continue
        try:
            playlist_refs.append(normalize_playlist_ref(ref))
            continue
        except SourceRefError:
            pass
        try:
            video_refs.append(normalize_video_ref(ref))
        except SourceRefError as error:
            raise SourceRefError(
                f"Could not recognize {ref!r}. Paste a YouTube video or public playlist URL/ID."
            ) from error
    return video_refs, playlist_refs


def queue_source_sync(storage: Storage, playlist_ref: str) -> tuple[int, bool]:
    """Register a playlist and enqueue restartable discovery for the daemon."""
    normalized = normalize_playlist_ref(playlist_ref)
    playlist_id = add_source(storage, ref=normalized, source_type=SourceType.PLAYLIST)
    job_id = storage.enqueue(
        job_type=SYNC_SOURCE,
        subject_type=SUBJECT_PLAYLIST,
        subject_id=playlist_id,
    )
    return playlist_id, job_id is not None


def ingest_refs(storage: Storage, refs: Iterable[str], *, source_ref: str = LINK_LIST_REF) -> SyncReport:
    """Import videos from a list of URLs/IDs. Idempotent (FR-012).

    Blank lines and `#` comments are skipped so a hand-kept list stays hand-kept.
    """
    # Validate the whole batch before its first write. A bad second line must not
    # leave the first line half-imported when this use case is called outside an
    # HTTP transaction boundary.
    video_ids = [
        normalize_video_ref(line)
        for raw in refs
        if (line := raw.strip()) and not line.startswith("#")
    ]
    playlist_id = storage.upsert_playlist(
        youtube_ref=source_ref, source_type=SourceType.LINK_LIST, title="Imported links"
    )

    seen = len(video_ids)
    new = 0
    for video_id in video_ids:
        video = DiscoveredVideo(youtube_video_id=video_id)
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
