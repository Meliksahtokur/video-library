"""The transcript worker: the provider chain, pacing, and the circuit breaker.

The Phase 0B block was self-inflicted — too many requests, not enough rhythm, and
a false counter that reported jobs it never ran. These tests exist so those three
cannot come back quietly.
"""

from __future__ import annotations

import pytest

from video_library.fakes import FakeLlmProvider, FakeTranscriptProvider, segments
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
    normalize_playlist_ref,
    partition_ingest_refs,
)
from video_library.storage import Storage
from video_library.worker import (
    fetch_with_chain,
    run_enrichment_worker,
    run_transcript_worker,
)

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
        "vid_a",
        status=TranscriptStatus.RETRYABLE_ERROR,
        error_class=ErrorClass.BLOCKED,
        summary="RequestBlocked",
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
        cur.execute(
            "SELECT count(*) FROM jobs WHERE state = 'pending' AND job_type = 'fetch_transcript'"
        )
        assert cur.fetchone() == (0,), "no transcript job may stay claimable while the circuit is open"

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT state, attempt, error_summary FROM jobs "
            "WHERE subject_id = %s AND job_type = 'fetch_transcript'",
            (blocked_video,),
        )
        state, attempt, error_summary = cur.fetchone()  # type: ignore[misc]

    assert state == "deferred"
    assert attempt == 0, "a block must not spend the job's retry budget"
    assert error_summary == "fake_transcript: RequestBlocked"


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


# -- enrichment -------------------------------------------------------------


def _stored_transcript(storage: Storage, video_id: int, *texts: str) -> None:
    """Store a transcript and move the video the way the transcript worker would.

    Writing the row without the state changes would leave a video the enrichment
    worker is not allowed to finish — a shape production never produces.
    """
    provider = FakeTranscriptProvider()
    provider.set_found("x", segments(*texts))
    storage.save_transcript(video_id=video_id, result=provider.fetch("x", LANGUAGES))
    storage.advance_video_state(video_id, VideoState.TRANSCRIPT_READY)
    storage.advance_video_state(video_id, VideoState.ENRICHMENT_PENDING)


def _llm_output() -> dict:
    return {
        "title": "Agents and Pipelines",
        "summary_short": "A short summary.",
        "learning_document": "## Agents\n\nA deep, structured learning document.",
        "sections": [{"start_ms": 0, "end_ms": 5_000, "gist": "g", "topics": ["agents"]}],
        "topics": ["agents", "pipelines"],
        "entities": [],
        "keywords": [],
        "content_type": "talk",
        "level": "advanced",
        "purpose": ["learning"],
        "language": "en",
    }


def test_enrichment_writes_an_artifact_and_proposals(storage: Storage) -> None:
    video_id = _seed_video(storage)
    _stored_transcript(storage, video_id, "hello world", "second line")
    storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)

    llm = FakeLlmProvider(_llm_output())
    report = run_enrichment_worker(storage, llm, max_jobs=5)

    assert (report.written, report.failed) == (1, 0)
    assert report.proposals == 2
    assert storage.get_video_state(video_id) is VideoState.COMPLETE

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT model, provider, prompt_version, output FROM artifacts")
        model, provider, prompt_version, output = cur.fetchone()  # type: ignore[misc]

    assert (model, provider) == ("fake-model-1", "fake_llm")
    assert prompt_version  # provenance is not optional
    assert output["summary_short"] == "A short summary."


def test_an_unchanged_transcript_does_not_buy_a_second_llm_call(storage: Storage) -> None:
    """FR-005, and the reason the whole cache key exists."""
    video_id = _seed_video(storage)
    _stored_transcript(storage, video_id, "hello world")
    storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)

    llm = FakeLlmProvider(_llm_output())
    run_enrichment_worker(storage, llm, max_jobs=5)

    # The same work comes round again — a re-scan, a re-run, a cron tick.
    storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)
    second = run_enrichment_worker(storage, llm, max_jobs=5)

    assert second.cached == 1
    assert second.written == 0
    assert len(llm.calls) == 1, "the model must not be asked twice about the same transcript"


def test_the_same_topic_from_two_videos_merges_into_one_proposal(storage: Storage) -> None:
    """30 videos naming the same concept must not queue 30 rival rows."""
    for name in ("vid_a", "vid_b"):
        video_id = _seed_video(storage, name)
        _stored_transcript(storage, video_id, f"content of {name}")
        storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)

    llm = FakeLlmProvider(_llm_output())
    report = run_enrichment_worker(storage, llm, max_jobs=5)

    assert report.written == 2
    assert report.proposals == 2, "two distinct topics, seen twice each"

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT count(*) FROM taxonomy_proposals")
        assert cur.fetchone() == (2,)
        cur.execute("SELECT max(occurrence_count) FROM taxonomy_proposals")
        assert cur.fetchone() == (2,)


def test_enrichment_never_creates_a_taxonomy_node(storage: Storage) -> None:
    """One video cannot open a category. That is the whole governance rule."""
    video_id = _seed_video(storage)
    _stored_transcript(storage, video_id, "hello")
    storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)

    run_enrichment_worker(storage, FakeLlmProvider(_llm_output()), max_jobs=5)

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT count(*) FROM taxonomy_nodes")
        assert cur.fetchone() == (0,)


def test_a_hallucinated_timestamp_fails_the_job_instead_of_being_stored(storage: Storage) -> None:
    video_id = _seed_video(storage)
    _stored_transcript(storage, video_id, "hello")
    storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)

    bad = _llm_output()
    bad["sections"] = [{"start_ms": 0, "end_ms": 9_999_999, "gist": "g", "topics": []}]
    report = run_enrichment_worker(storage, FakeLlmProvider(bad), max_jobs=5)

    assert report.failed == 1
    assert report.written == 0
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT count(*) FROM artifacts")
        assert cur.fetchone() == (0,)


def test_a_video_without_a_transcript_fails_rather_than_calling_the_model(storage: Storage) -> None:
    video_id = _seed_video(storage)
    storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)

    llm = FakeLlmProvider(_llm_output())
    report = run_enrichment_worker(storage, llm, max_jobs=5)

    assert report.failed == 1
    assert llm.calls == []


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
    assert report.already_present == 2


def test_ingest_is_idempotent_across_runs(storage: Storage) -> None:
    """FR-012: the same file twice creates no duplicate video or job."""
    refs = ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    first = ingest_refs(storage, refs)
    second = ingest_refs(storage, refs)

    assert (first.new, second.new) == (2, 0)
    assert second.already_present == 2

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT count(*) FROM videos")
        assert cur.fetchone() == (2,)
        # Two jobs per new video: fetch_transcript + fetch_metadata.
        cur.execute("SELECT count(*) FROM jobs")
        assert cur.fetchone() == (4,)


def test_ingest_skips_blanks_and_comments(storage: Storage) -> None:
    report = ingest_refs(storage, ["# a note", "", "   ", "aaaaaaaaaaa"])

    assert report.seen == 1


def test_ingest_rejects_a_reference_it_cannot_normalize(storage: Storage) -> None:
    with pytest.raises(SourceRefError):
        ingest_refs(storage, ["https://example.com/not-a-video"])


def test_ingest_validates_the_whole_batch_before_writing(storage: Storage) -> None:
    with pytest.raises(SourceRefError):
        ingest_refs(storage, ["aaaaaaaaaaa", "https://example.com/not-a-video"])

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT count(*) FROM videos")
        assert cur.fetchone() == (0,)
        cur.execute("SELECT count(*) FROM playlists")
        assert cur.fetchone() == (0,)


def test_normalize_video_ref_handles_the_url_shapes() -> None:
    for ref in (
        "https://www.youtube.com/watch?v=aaaaaaaaaaa&t=42",
        "https://youtu.be/aaaaaaaaaaa",
        "https://www.youtube.com/shorts/aaaaaaaaaaa",
        "https://www.youtube.com/live/aaaaaaaaaaa",
        "https://www.youtube-nocookie.com/embed/aaaaaaaaaaa?rel=0",
        "https://music.youtube.com/watch?feature=share&v=aaaaaaaaaaa",
        "www.youtube.com/watch?si=tracking&v=aaaaaaaaaaa",
        "<https://youtu.be/aaaaaaaaaaa?si=tracking>",
        "aaaaaaaaaaa",
    ):
        assert normalize_video_ref(ref) == "aaaaaaaaaaa"


def test_normalize_video_ref_rejects_non_youtube_urls_with_a_video_parameter() -> None:
    with pytest.raises(SourceRefError, match="individual YouTube video URL"):
        normalize_video_ref("https://example.com/watch?v=aaaaaaaaaaa")


def test_playlist_urls_and_ids_are_normalized_for_source_sync() -> None:
    playlist_id = "PLaVnBFBK4PI4"
    assert normalize_playlist_ref(playlist_id) == playlist_id
    assert (
        normalize_playlist_ref(
            f"https://youtube.com/playlist?list={playlist_id}&si=tracking"
        )
        == playlist_id
    )


def test_mixed_admin_refs_are_validated_and_partitioned() -> None:
    videos, playlists = partition_ingest_refs(
        [
            "https://youtu.be/aaaaaaaaaaa",
            "https://youtube.com/playlist?list=PLaVnBFBK4PI4",
        ]
    )
    assert videos == ["https://youtu.be/aaaaaaaaaaa"]
    assert playlists == ["https://youtube.com/playlist?list=PLaVnBFBK4PI4"]


def test_mixed_admin_refs_accept_public_channel_handles() -> None:
    videos, sources = partition_ingest_refs(
        ["bbbbbbbbbbb", "https://www.youtube.com/@Video_Library/videos"]
    )
    assert videos == ["bbbbbbbbbbb"]
    assert sources == ["https://www.youtube.com/@Video_Library/videos"]
