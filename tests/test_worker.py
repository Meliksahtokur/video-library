"""The transcript worker: the provider chain, pacing, and the circuit breaker.

The Phase 0B block was self-inflicted — too many requests, not enough rhythm, and
a false counter that reported jobs it never ran. These tests exist so those three
cannot come back quietly.
"""

from __future__ import annotations

import pytest

from video_library.fakes import FakeTranscriptProvider, segments
from video_library.models import (
    DiscoveredVideo,
    ErrorClass,
    SourceType,
    TranscriptStatus,
    VideoState,
)
from video_library.services import (
    SourceRefError,
    add_source,
    ingest_refs,
    ingest_video,
    normalize_video_ref,
)
from video_library.storage import Storage
from video_library.worker import fetch_with_chain, run_transcript_worker

pytestmark = pytest.mark.postgres

LANGUAGES = ["en"]


class _Recorder:
    """Captures pacing without spending real time."""

    def __init__(self) -> None:
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def jitter(self, low: float, high: float) -> float:
        return (low + high) / 2


def _seed_video(storage: Storage, youtube_id: str = "vid_a") -> int:
    """Seed a video the way ingest does it, so its state is what the worker expects."""
    playlist = add_source(storage, ref="PL_test", source_type=SourceType.PLAYLIST)
    video_id, created = ingest_video(
        storage, DiscoveredVideo(youtube_video_id=youtube_id), playlist_id=playlist
    )
    assert created
    return video_id


# -- the provider chain -----------------------------------------------------


def test_the_fallback_is_not_called_when_the_primary_succeeds() -> None:
    """Calling both for every video is what doubled our traffic in Phase 0B."""
    primary = FakeTranscriptProvider()
    primary.set_found("vid_a", segments("hello"))
    fallback = FakeTranscriptProvider()
    recorder = _Recorder()

    result = fetch_with_chain(
        [primary, fallback], "vid_a", LANGUAGES, sleep=recorder.sleep, jitter=recorder.jitter
    )

    assert result.status is TranscriptStatus.FOUND
    assert primary.calls == ["vid_a"]
    assert fallback.calls == []


def test_the_fallback_runs_when_the_primary_cannot_find_it() -> None:
    """A different extraction path may still have it."""
    primary = FakeTranscriptProvider()
    fallback = FakeTranscriptProvider()
    fallback.set_found("vid_a", segments("recovered"))
    recorder = _Recorder()

    result = fetch_with_chain(
        [primary, fallback], "vid_a", LANGUAGES, sleep=recorder.sleep, jitter=recorder.jitter
    )

    assert result.status is TranscriptStatus.FOUND
    assert result.provider == fallback.name
    assert fallback.calls == ["vid_a"]


def test_a_block_stops_the_chain_instead_of_trying_the_fallback() -> None:
    """The fallback shares our IP. Trying it after a block is just more load."""
    primary = FakeTranscriptProvider()
    primary.set_error(
        "vid_a", status=TranscriptStatus.RETRYABLE_ERROR, error_class=ErrorClass.BLOCKED
    )
    fallback = FakeTranscriptProvider()
    fallback.set_found("vid_a", segments("would have worked"))
    recorder = _Recorder()

    result = fetch_with_chain(
        [primary, fallback], "vid_a", LANGUAGES, sleep=recorder.sleep, jitter=recorder.jitter
    )

    assert result.error_class is ErrorClass.BLOCKED
    assert fallback.calls == []


def test_a_rate_limit_also_stops_the_chain() -> None:
    primary = FakeTranscriptProvider()
    primary.set_error(
        "vid_a", status=TranscriptStatus.RETRYABLE_ERROR, error_class=ErrorClass.RATE_LIMITED
    )
    fallback = FakeTranscriptProvider()
    recorder = _Recorder()

    fetch_with_chain(
        [primary, fallback], "vid_a", LANGUAGES, sleep=recorder.sleep, jitter=recorder.jitter
    )

    assert fallback.calls == []


def test_the_chain_paces_between_providers() -> None:
    primary = FakeTranscriptProvider()
    fallback = FakeTranscriptProvider()
    fallback.set_found("vid_a", segments("x"))
    recorder = _Recorder()

    fetch_with_chain(
        [primary, fallback], "vid_a", LANGUAGES, sleep=recorder.sleep, jitter=recorder.jitter
    )

    assert recorder.sleeps == [6.0]


# -- the worker -------------------------------------------------------------


def test_a_found_transcript_is_stored_and_queued_for_enrichment(storage: Storage) -> None:
    video_id = _seed_video(storage)
    provider = FakeTranscriptProvider()
    provider.set_found("vid_a", segments("hello world", "second line"))
    recorder = _Recorder()

    report = run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=5,
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )

    assert (report.claimed, report.stored) == (1, 1)
    assert storage.get_video_state(video_id) is VideoState.ENRICHMENT_PENDING

    # The transcript is really there — this is the whole point of the phase.
    with storage._conn.cursor() as cur:  # noqa: SLF001 - asserting on stored truth
        cur.execute("SELECT segment_count, language, is_generated FROM transcripts")
        assert cur.fetchone() == (2, "en", True)


def test_a_block_defers_the_job_and_stops_the_run(storage: Storage) -> None:
    """The Phase 0B lesson, enforced: stop, do not march the batch into the wall."""
    blocked_video = _seed_video(storage, "vid_a")
    _seed_video(storage, "vid_b")

    provider = FakeTranscriptProvider()
    provider.set_error(
        "vid_a", status=TranscriptStatus.RETRYABLE_ERROR, error_class=ErrorClass.BLOCKED
    )
    provider.set_found("vid_b", segments("never reached"))
    recorder = _Recorder()

    report = run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=10,
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )

    assert report.blocked is True
    assert report.circuit_opened_on is ErrorClass.BLOCKED
    assert report.stored == 0
    # The second video was never touched — the run stopped, it did not sweep on.
    assert provider.calls == ["vid_a"]

    # Both the blocked job and the untouched one moved: the block belongs to the
    # provider, so leaving vid_b claimable would send the next cron tick straight
    # back into it.
    assert report.deferred == 2
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT count(*) FROM jobs WHERE state = 'pending'")
        assert cur.fetchone() == (0,), "no job may stay claimable while the circuit is open"

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT state, attempt FROM jobs WHERE subject_id = %s", (blocked_video,)
        )
        state, attempt = cur.fetchone()  # type: ignore[misc]

    assert state == "deferred"
    assert attempt == 0, "a block must not spend the job's retry budget"


def test_not_found_marks_the_video_for_recovery(storage: Storage) -> None:
    """No provider has it. That is a state to recover from, not an error to retry."""
    video_id = _seed_video(storage)
    provider = FakeTranscriptProvider()  # returns not_found by default
    recorder = _Recorder()

    report = run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=5,
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )

    assert report.not_found == 1
    assert storage.get_video_state(video_id) is VideoState.NEEDS_TRANSCRIPT


def test_the_worker_paces_between_jobs(storage: Storage) -> None:
    _seed_video(storage, "vid_a")
    _seed_video(storage, "vid_b")

    provider = FakeTranscriptProvider()
    provider.set_found("vid_a", segments("a"))
    provider.set_found("vid_b", segments("b"))
    recorder = _Recorder()

    run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=10,
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )

    # One gap between two jobs; none before the first.
    assert recorder.sleeps == [6.0]


def test_max_jobs_bounds_the_run(storage: Storage) -> None:
    """A bounded run is what makes an unattended batch safe to start."""
    for index in range(5):
        _seed_video(storage, f"vid_{index}")

    provider = FakeTranscriptProvider()
    for index in range(5):
        provider.set_found(f"vid_{index}", segments("x"))
    recorder = _Recorder()

    report = run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=2,
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )

    assert report.claimed == 2
    assert len(provider.calls) == 2


def test_an_empty_queue_is_not_an_error(storage: Storage) -> None:
    provider = FakeTranscriptProvider()
    recorder = _Recorder()

    report = run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=5,
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )

    assert report.claimed == 0
    assert provider.calls == []


# -- ingest -----------------------------------------------------------------


def test_ingest_normalizes_urls_and_ids_to_one_video(storage: Storage) -> None:
    """The same video as a watch URL, a shorts URL and a bare ID is one row."""
    report = ingest_refs(
        storage,
        [
            "https://www.youtube.com/watch?v=aaaaaaaaaaa",
            "https://youtu.be/aaaaaaaaaaa",
            "aaaaaaaaaaa",
        ],
    )

    assert report.seen == 3
    assert report.new == 1
    assert report.skipped == 2


def test_ingest_is_idempotent_across_runs(storage: Storage) -> None:
    """FR-012: the same file twice creates no duplicate video or job."""
    refs = ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    first = ingest_refs(storage, refs)
    second = ingest_refs(storage, refs)

    assert (first.new, second.new) == (2, 0)
    assert second.skipped == 2

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT count(*) FROM videos")
        assert cur.fetchone() == (2,)
        cur.execute("SELECT count(*) FROM jobs")
        assert cur.fetchone() == (2,)


def test_ingest_skips_blanks_and_comments(storage: Storage) -> None:
    report = ingest_refs(storage, ["# a note", "", "   ", "aaaaaaaaaaa"])

    assert report.seen == 1


def test_ingest_rejects_a_reference_it_cannot_normalize(storage: Storage) -> None:
    with pytest.raises(SourceRefError):
        ingest_refs(storage, ["https://example.com/not-a-video"])


def test_normalize_video_ref_handles_the_url_shapes() -> None:
    for ref in (
        "https://www.youtube.com/watch?v=aaaaaaaaaaa&t=42",
        "https://youtu.be/aaaaaaaaaaa",
        "https://www.youtube.com/shorts/aaaaaaaaaaa",
        "https://www.youtube.com/live/aaaaaaaaaaa",
        "aaaaaaaaaaa",
    ):
        assert normalize_video_ref(ref) == "aaaaaaaaaaa"
