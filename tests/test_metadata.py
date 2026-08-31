"""The metadata layer: the oEmbed adapter and the metadata worker.

Metadata is the deterministic publisher layer (taxonomy.md §0): no LLM, a lighter
endpoint than captions, and — crucially — the same block handling, because a
refusal there must park the queue instead of the next caller walking into it.
"""

from __future__ import annotations

import json
import urllib.error

import pytest

from video_library.adapters.youtube_metadata import OEmbedMetadataProvider, channel_key
from video_library.models import (
    DiscoveredVideo,
    ErrorClass,
    MetadataResult,
    SourceType,
    TranscriptStatus,
    VideoMetadata,
)
from video_library.services import add_source, ingest_video
from video_library.storage import Storage
from video_library.worker import FETCH_METADATA, run_metadata_worker


# -- the oEmbed adapter (no network) ---------------------------------------


class _Response:
    def __init__(self, body: str) -> None:
        self._body = body

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def read(self) -> str:
        return self._body


def _opener_returning(payload: dict[str, object]):
    def _open(url: str, *, timeout: float):
        return _Response(json.dumps(payload))

    return _open


def _opener_raising(exc: Exception):
    def _open(url: str, *, timeout: float):
        raise exc

    return _open


def test_channel_key_parses_handle_and_channel_id() -> None:
    assert channel_key("https://www.youtube.com/@RickAstleyYT") == "@RickAstleyYT"
    assert channel_key("https://www.youtube.com/channel/UC1234567890123456789012") == (
        "UC1234567890123456789012"
    )
    assert channel_key(None) is None
    assert channel_key("https://www.youtube.com/") is None


def test_a_found_video_yields_title_and_publisher() -> None:
    provider = OEmbedMetadataProvider(
        opener=_opener_returning(
            {
                "title": "  A Real Title  ",
                "author_name": "  A Channel  ",
                "author_url": "https://www.youtube.com/@AChannel",
            }
        )
    )
    result = provider.fetch("vid_a")
    assert result.status is TranscriptStatus.FOUND
    assert result.metadata == VideoMetadata(
        title="A Real Title",
        channel_title="A Channel",
        channel_id="@AChannel",
        channel_url="https://www.youtube.com/@AChannel",
    )


def test_a_private_or_removed_video_is_not_found_not_a_retry() -> None:
    for code in (401, 403, 404):
        provider = OEmbedMetadataProvider(
            opener=_opener_raising(urllib.error.HTTPError("u", code, "no", {}, None))  # type: ignore[arg-type]
        )
        result = provider.fetch("vid_a")
        assert result.status is TranscriptStatus.NOT_FOUND
        assert result.error_class is ErrorClass.NOT_AVAILABLE


def test_a_429_is_a_rate_limit_so_the_circuit_can_open() -> None:
    provider = OEmbedMetadataProvider(
        opener=_opener_raising(urllib.error.HTTPError("u", 429, "slow", {}, None))  # type: ignore[arg-type]
    )
    result = provider.fetch("vid_a")
    assert result.status is TranscriptStatus.RETRYABLE_ERROR
    assert result.error_class is ErrorClass.RATE_LIMITED


def test_network_trouble_is_retryable_never_terminal() -> None:
    provider = OEmbedMetadataProvider(opener=_opener_raising(urllib.error.URLError("boom")))
    result = provider.fetch("vid_a")
    assert result.status is TranscriptStatus.RETRYABLE_ERROR
    assert result.error_class is ErrorClass.NETWORK


def test_a_response_without_a_title_is_a_parse_change() -> None:
    provider = OEmbedMetadataProvider(opener=_opener_returning({"author_name": "x"}))
    result = provider.fetch("vid_a")
    assert result.status is TranscriptStatus.TERMINAL_ERROR
    assert result.error_class is ErrorClass.PARSE_CHANGED


# -- the metadata worker (real PostgreSQL) ---------------------------------

pytestmark = pytest.mark.postgres


class _StubMetadataProvider:
    name = "stub_metadata"

    def __init__(self, result: MetadataResult) -> None:
        self._result = result
        self.calls: list[str] = []

    def fetch(self, youtube_id: str) -> MetadataResult:
        self.calls.append(youtube_id)
        return self._result


def _seed_video(storage: Storage, youtube_id: str = "vid_meta") -> int:
    playlist = add_source(storage, ref="PL_meta", source_type=SourceType.PLAYLIST)
    video_id, created = ingest_video(
        storage, DiscoveredVideo(youtube_video_id=youtube_id), playlist_id=playlist
    )
    assert created
    return video_id


def test_ingest_enqueues_a_metadata_job(storage: Storage) -> None:
    video_id = _seed_video(storage)
    job = storage.claim(job_type=FETCH_METADATA, owner="t")
    assert job is not None
    assert job.subject_id == video_id


def test_a_found_metadata_job_fills_the_publisher_columns(storage: Storage) -> None:
    video_id = _seed_video(storage)
    provider = _StubMetadataProvider(
        MetadataResult(
            status=TranscriptStatus.FOUND,
            provider="stub_metadata",
            metadata=VideoMetadata(
                title="Real Title", channel_title="Real Channel", channel_id="@Real"
            ),
        )
    )

    report = run_metadata_worker(storage, provider, max_jobs=5)

    assert (report.stored, report.failed, report.deferred) == (1, 0, 0)
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT title, channel_title, channel_id FROM videos WHERE id = %s", (video_id,))
        assert cur.fetchone() == ("Real Title", "Real Channel", "@Real")


def test_a_rate_limit_defers_only_the_failing_job(storage: Storage) -> None:
    """2026-07-20 lesson: a single 429 must not park the whole queue for hours.

    Two videos are seeded. Both come back as `RATE_LIMITED`. The first one
    defers the job for minutes; the second also defers for minutes because
    the worker's repetition counter is below the escalation threshold. No
    other claimable jobs are parked and the circuit does not open.
    """
    _seed_video(storage, "vid_one")
    _seed_video(storage, "vid_two")
    provider = _StubMetadataProvider(
        MetadataResult(
            status=TranscriptStatus.RETRYABLE_ERROR,
            provider="stub_metadata",
            error_class=ErrorClass.RATE_LIMITED,
        )
    )

    report = run_metadata_worker(storage, provider, max_jobs=5)

    assert report.blocked is False
    assert report.circuit_opened_on is None
    assert report.deferred == 2
    assert len(provider.calls) == 2

    # The retry window is minutes, not hours. `RATE_LIMIT_BACKOFF` is 5
    # minutes; with the seconds-precision datetime subtraction it ends up as
    # a few hundred seconds at most, never ~6 hours.
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT extract(epoch FROM (retry_at - now())) FROM jobs "
            "WHERE job_type = 'fetch_metadata' AND state = 'deferred'"
        )
        retry_in_seconds = [row[0] for row in cur.fetchall()]
    assert retry_in_seconds, "the failing jobs should be deferred"
    assert max(retry_in_seconds) < 30 * 60, (
        "a single 429 must defer for minutes, not hours "
        f"(observed retry_in seconds: {retry_in_seconds})"
    )


def test_a_block_defers_the_whole_queue_and_stops(storage: Storage) -> None:
    """A real block keeps the hours-scale, whole-queue behaviour (goal gate 5)."""
    _seed_video(storage, "vid_one")
    _seed_video(storage, "vid_two")
    provider = _StubMetadataProvider(
        MetadataResult(
            status=TranscriptStatus.RETRYABLE_ERROR,
            provider="stub_metadata",
            error_class=ErrorClass.BLOCKED,
        )
    )

    report = run_metadata_worker(storage, provider, max_jobs=5)

    # Hours-scale, whole queue, run stops — the behaviour we are deliberately
    # keeping. A regression on this is the failure mode the goal is protecting
    # against the other way: the breaker becoming too lenient.
    assert report.blocked is True
    assert report.circuit_opened_on is ErrorClass.BLOCKED
    assert report.deferred == 2
    assert len(provider.calls) == 1

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT extract(epoch FROM (retry_at - now())) FROM jobs "
            "WHERE job_type = 'fetch_metadata' AND state = 'deferred'"
        )
        retry_in_seconds = [row[0] for row in cur.fetchall()]
    assert retry_in_seconds
    assert min(retry_in_seconds) > 3 * 3600, (
        "a real block must defer for hours, not minutes "
        f"(observed retry_in seconds: {retry_in_seconds})"
    )


def test_a_private_video_fails_without_retry(storage: Storage) -> None:
    _seed_video(storage)
    provider = _StubMetadataProvider(
        MetadataResult(
            status=TranscriptStatus.NOT_FOUND,
            provider="stub_metadata",
            error_class=ErrorClass.NOT_AVAILABLE,
            error_summary="http_403",
        )
    )

    report = run_metadata_worker(storage, provider, max_jobs=5)

    assert (report.stored, report.not_found) == (0, 1)
    assert storage.claim(job_type=FETCH_METADATA, owner="t") is None
