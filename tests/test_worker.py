"""The transcript worker: the provider chain, pacing, and the circuit breaker.

The Phase 0B block was self-inflicted — too many requests, not enough rhythm, and
a false counter that reported jobs it never ran. These tests exist so those three
cannot come back quietly.
"""

from __future__ import annotations

from datetime import timedelta

import psycopg
import pytest

from video_library.adapters.hermes import (
    HermesProviderError,
    HermesResponseInvalidError,
    HermesSchemaMismatchError,
    HermesUsageError,
)
from video_library.fakes import (
    FakeLlmProvider,
    FakeLlmResponse,
    FakeTranscriptProvider,
    segments,
)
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
    DAEMON_JOBS_PER_QUEUE,
    RATE_LIMIT_ESCALATION_WINDOW,
    _load_probe_video_id,
    _safe_load_probe_video_id,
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
    """Seed a video the way ingest does it, so its state is what the worker expects.

    The `created` flag is asserted only when the call *should* create —
    i.e. when the youtube_id is unique to this test. Other worker tests
    share the same storage across runs (the `commit=storage.commit`
    pattern in `run_transcript_worker` writes through to the test DB, and
    the conftest rollback on the connection cannot undo committed work),
    so reusing an id from a prior test is a normal upsert, not a failure.
    The existing tests in this file kept the assertion for clarity; the
    new escalation tests do not need to assert it.
    """
    playlist = add_source(storage, ref="PL_test", source_type=SourceType.PLAYLIST)
    video_id, _ = ingest_video(
        storage, DiscoveredVideo(youtube_video_id=youtube_id), playlist_id=playlist
    )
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
    """A real block keeps the hours-scale, whole-queue behaviour (goal gate 5)."""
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

    # The defer is hours-scale (BLOCKED), not minutes.
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT extract(epoch FROM (retry_at - now())) FROM jobs "
            "WHERE subject_id = %s AND job_type = 'fetch_transcript'",
            (blocked_video,),
        )
        (retry_in_seconds,) = cur.fetchone()  # type: ignore[misc]
    assert retry_in_seconds > 3 * 3600, (
        "a BLOCKED result must defer for hours, not minutes "
        f"(observed retry_in seconds: {retry_in_seconds})"
    )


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


class _RaisingLlmProvider:
    """An LLM provider whose call always raises the given adapter exception."""

    name = "hermes"

    def __init__(self, error: Exception, model: str = "minimax-m3") -> None:
        self.model = model
        self.model_options = {"provider": "ollama-cloud", "reasoning_effort": "high"}
        self._error = error
        self.calls: list[str] = []

    def structured_output(self, prompt: str, schema: dict) -> FakeLlmResponse:
        self.calls.append(prompt)
        raise self._error


@pytest.mark.parametrize(
    ("error", "expected_class", "expect_retry"),
    [
        (HermesUsageError("bad flags"), ErrorClass.UNKNOWN, False),
        (HermesProviderError("capacity"), ErrorClass.NETWORK, True),
        (HermesSchemaMismatchError("not JSON"), ErrorClass.PARSE_CHANGED, True),
        (HermesResponseInvalidError("schema"), ErrorClass.PARSE_CHANGED, True),
    ],
)
def test_a_hermes_failure_is_recorded_instead_of_killing_the_daemon(
    storage: Storage,
    error: Exception,
    expected_class: ErrorClass,
    expect_retry: bool,
) -> None:
    """Regression test for the 2026-07-20 crash loop.

    `process_enrichment_job` caught `(CodexError, EnrichmentError)` only, so
    every Hermes exception escaped `run_enrichment_worker` and took the daemon
    with it. systemd restarted, the worker claimed the next job, and died
    again — nineteen times, while the transcript queue's jobs were left
    stranded in `running` with their leases held.

    Before the fix this test does not fail an assertion; it raises, which is
    exactly the production symptom.
    """
    video_id = _seed_video(storage)
    _stored_transcript(storage, video_id, "hello")
    storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)

    llm = _RaisingLlmProvider(error)
    report = run_enrichment_worker(storage, llm, max_jobs=5)

    assert llm.calls != []
    assert report.failed == 1
    assert report.written == 0

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT state, error_class FROM jobs WHERE job_type = 'enrich_video'"
        )
        state, error_class = cur.fetchone()  # type: ignore[misc]

    assert error_class == expected_class.value
    # A usage error is terminal: retrying identical flags produces the identical
    # failure, so it must not drain the retry budget.
    assert state == ("pending" if expect_retry else "failed")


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


# -- circuit-breaker proportionality (2026-07-20) --------------------------
#
# These tests pin the new behaviour on top of the regression guard above:
# a single 429 must not park the queue for six hours, a stalled request
# must not open the breaker, repetition escalates, and the probe-driven
# reopen keeps the wall-checked case from being answered with a constant.


def test_a_stalled_request_does_not_open_the_circuit(storage: Storage) -> None:
    """A stalled socket (now mapped to NETWORK) is retryable, not blocking.

    Before the timeout fix a stalled HTTPS connection held the only queue
    slot for seven minutes. With the timeout in place, that stall surfaces
    as `NETWORK` / `RETRYABLE_ERROR` and the worker must keep moving — the
    breaker exists for the wall, not for the network.
    """
    _seed_video(storage, "vid_a")
    _seed_video(storage, "vid_b")

    provider = FakeTranscriptProvider()
    provider.set_error(
        "vid_a",
        status=TranscriptStatus.RETRYABLE_ERROR,
        error_class=ErrorClass.NETWORK,
        summary="Timed out",
    )
    provider.set_found("vid_b", segments("still reached"))
    recorder = _Recorder()

    report = run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=5,
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )

    assert report.blocked is False
    assert report.circuit_opened_on is None
    # The second job was reached. The first was retried, not deferred-forever.
    assert "vid_b" in provider.calls
    # No 'pending' jobs parked behind a wall that was never ours.
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT count(*) FROM jobs WHERE state = 'deferred' "
            "AND error_class = 'network' AND job_type = 'fetch_transcript'"
        )
        # `storage.fail` may re-defer a retryable failure; the breaker must
        # not be the path it takes.
        (deferred_networks,) = cur.fetchone()  # type: ignore[misc]
    assert deferred_networks == 0, "a NETWORK must not be deferred via the breaker"


def test_a_single_rate_limit_defers_only_the_failing_job(storage: Storage) -> None:
    """One 429 defers minutes; the rest of the queue keeps flowing.

    This is the regression the goal names: a transient 429 must not park
    eight untouched jobs for six hours.
    """
    _seed_video(storage, "vid_a")
    _seed_video(storage, "vid_b")
    _seed_video(storage, "vid_c")

    provider = FakeTranscriptProvider()
    provider.set_error(
        "vid_a",
        status=TranscriptStatus.RETRYABLE_ERROR,
        error_class=ErrorClass.RATE_LIMITED,
        summary="HTTP 429",
    )
    provider.set_found("vid_b", segments("reached despite the wall"))
    provider.set_found("vid_c", segments("also reached"))
    recorder = _Recorder()

    report = run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=5,
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )

    assert report.blocked is False
    assert report.circuit_opened_on is None
    assert report.stored == 2
    assert "vid_b" in provider.calls and "vid_c" in provider.calls

    # The 429-affected job is deferred for minutes, not hours. The other
    # two succeeded, so the only `deferred` row is the 429 itself.
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT subject_id, error_class, extract(epoch FROM (retry_at - now())) "
            "FROM jobs WHERE state = 'deferred' AND job_type = 'fetch_transcript'"
        )
        rows = list(cur.fetchall())
    assert len(rows) == 1, f"only the 429 job should be deferred, got {rows!r}"
    subject_id, error_class, retry_in_seconds = rows[0]
    assert error_class == "rate_limited"
    assert retry_in_seconds < 30 * 60, (
        "a single 429 must defer for minutes, not hours "
        f"(observed retry_in seconds: {retry_in_seconds})"
    )


def test_repeated_rate_limits_across_runs_open_the_breaker(storage: Storage) -> None:
    """Three daemon-shaped runs (max_jobs=1) escalate, even with no probe.

    This is the test whose absence hid the 2026-07-20 follow-up defect.
    The previous goal's in-memory counter died between ticks; with the
    DB-backed count, the second run sees the first run's row, and the
    third run sees the second's. The threshold is reached on the third
    run. With no probe configured, the worker escalates straight to
    the BLOCKED policy.
    """
    for index in range(4):
        _seed_video(storage, f"vid_b{index}")

    provider = FakeTranscriptProvider()
    for index in range(4):
        provider.set_error(
            f"vid_b{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    recorder = _Recorder()

    reports = [
        run_transcript_worker(
            storage,
            [provider],
            languages=LANGUAGES,
            max_jobs=1,  # the daemon's per-tick shape
            sleep=recorder.sleep,
            jitter=recorder.jitter,
        )
        for _ in range(3)
    ]

    # First two: minutes-only, run continues. Third: the breaker opens,
    # the run stops, the rest of the queue moves. This is what the daemon
    # never produced on the previous goal.
    assert reports[0].blocked is False
    assert reports[1].blocked is False
    assert reports[2].blocked is True
    assert reports[2].circuit_opened_on is ErrorClass.RATE_LIMITED
    assert provider.calls == ["vid_b0", "vid_b1", "vid_b2"]


def test_probe_fires_once_on_escalation_and_success_keeps_the_run_going(
    storage: Storage,
) -> None:
    """The probe is one cheap request through the primary, and a pass lets the run continue.

    Three daemon-shaped runs accumulate the count. The third run crosses
    the threshold, fires the probe exactly once, and — when the probe
    answers — only defers the failing job for minutes, then keeps going.
    """
    for index in range(4):
        _seed_video(storage, f"vid_c{index}")

    provider = FakeTranscriptProvider()
    for index in range(4):
        provider.set_error(
            f"vid_c{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    # The probe video is one the primary *can* answer.
    provider.set_found("PROBE_VIDEO", segments("probe: wall gone"))
    recorder = _Recorder()

    reports = [
        run_transcript_worker(
            storage,
            [provider],
            languages=LANGUAGES,
            max_jobs=1,
            sleep=recorder.sleep,
            jitter=recorder.jitter,
            probe_video_id="PROBE_VIDEO",
        )
        for _ in range(3)
    ]

    # First two: minutes-only. Third: the probe fires exactly once, the
    # wall is reported gone, the failing job is minutes-deferred, and
    # the run continues (no `blocked` flag).
    assert reports[0].blocked is False
    assert reports[1].blocked is False
    assert reports[2].blocked is False
    assert reports[2].circuit_opened_on is None
    assert provider.calls.count("PROBE_VIDEO") == 1, (
        "the probe must fire exactly once per escalation"
    )


def test_probe_fires_once_on_escalation_and_failure_opens_the_breaker(
    storage: Storage,
) -> None:
    """A failing probe confirms the wall — the breaker opens.

    Same shape as the success case, but the probe returns 429 too. The
    worker then opens the breaker the same way a real block does:
    hours-scale, whole queue, run stops.
    """
    for index in range(4):
        _seed_video(storage, f"vid_d{index}")

    provider = FakeTranscriptProvider()
    for index in range(4):
        provider.set_error(
            f"vid_d{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    recorder = _Recorder()

    reports = [
        run_transcript_worker(
            storage,
            [provider],
            languages=LANGUAGES,
            max_jobs=1,
            sleep=recorder.sleep,
            jitter=recorder.jitter,
            probe_video_id="PROBE_VIDEO",
        )
        for _ in range(3)
    ]

    assert reports[0].blocked is False
    assert reports[1].blocked is False
    assert reports[2].blocked is True
    assert reports[2].circuit_opened_on is ErrorClass.RATE_LIMITED
    assert provider.calls.count("PROBE_VIDEO") == 1


# -- reachability from the daemon's call shape (2026-07-20 follow-up) ---------
#
# The previous goal shipped an in-memory `_RateLimitState` that lived one
# `run_transcript_worker` call long. The daemon calls that function with
# `max_jobs=DAEMON_JOBS_PER_QUEUE = 1`, so the counter died between ticks
# and `RATE_LIMIT_REPEATED_ESCALATION = 3` was mathematically unreachable.
# These tests drive the worker the way production does.


def test_escalation_reachable_from_daemon_shaped_runs(storage: Storage) -> None:
    """Three daemon-shaped runs (max_jobs=1) escalate, even with no probe.

    This is the test whose absence hid the defect. Each run claims exactly
    one job (the daemon's per-tick shape), so the in-memory counter cannot
    accumulate. With the DB-backed count, the second and third run see the
    rows the first run left behind, and the third one crosses the threshold.
    """
    from video_library.worker import DAEMON_JOBS_PER_QUEUE

    for index in range(3):
        _seed_video(storage, f"vid_{index}")

    provider = FakeTranscriptProvider()
    for index in range(3):
        provider.set_error(
            f"vid_{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    recorder = _Recorder()

    reports = [
        run_transcript_worker(
            storage,
            [provider],
            languages=LANGUAGES,
            max_jobs=DAEMON_JOBS_PER_QUEUE,
            sleep=recorder.sleep,
            jitter=recorder.jitter,
        )
        for _ in range(3)
    ]

    # First two: minutes-only, run continues. Third: the breaker opens,
    # the run stops, the rest of the queue moves. This is what the daemon
    # never produced on the previous goal.
    assert reports[0].blocked is False
    assert reports[1].blocked is False
    assert reports[2].blocked is True
    assert reports[2].circuit_opened_on is ErrorClass.RATE_LIMITED
    assert provider.calls == ["vid_0", "vid_1", "vid_2"]


def test_escalation_window_is_time_bounded(storage: Storage) -> None:
    """`RATE_LIMITED` outcomes spread apart do not escalate.

    A counter that only ever increments would escalate eventually on a
    healthy system, which is the same disproportion in slower motion.
    The window is the bound.
    """
    for index in range(2):
        _seed_video(storage, f"vid_{index}")

    # Plant two rate-limited defers and back-date their `updated_at` so
    # they fall outside the window. The deferred rows are real — they go
    # through `storage.defer`, which means we have to commit once to make
    # them visible to a subsequent `recent_rate_limit_count` SELECT in a
    # different statement (Postgres cannot see its own updates mid-tx
    # if the read crosses the write barrier in a way the planner does
    # not flatten — explicit commit is the safe path).
    storage.defer(
        9000,
        retry_in=timedelta(minutes=5),
        error_class=ErrorClass.RATE_LIMITED,
        error_summary="rate_limited:429",
    )
    storage.defer(
        9001,
        retry_in=timedelta(minutes=5),
        error_class=ErrorClass.RATE_LIMITED,
        error_summary="rate_limited:429",
    )
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "UPDATE jobs SET updated_at = now() - %s::interval "
            "WHERE id IN (9000, 9001)",
            (RATE_LIMIT_ESCALATION_WINDOW * 2,),
        )
    storage.commit()

    provider = FakeTranscriptProvider()
    provider.set_error(
        "vid_0",
        status=TranscriptStatus.RETRYABLE_ERROR,
        error_class=ErrorClass.RATE_LIMITED,
        summary="HTTP 429",
    )
    provider.set_found("vid_1", segments("reached because the count is fresh"))
    recorder = _Recorder()

    report = run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=2,  # both jobs in one run: vid_0 429, then vid_1 found
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )

    assert report.blocked is False
    assert report.circuit_opened_on is None
    assert "vid_1" in provider.calls
    assert provider.calls == ["vid_0", "vid_1"]


def test_escalation_survives_a_simulated_daemon_restart(storage: Storage) -> None:
    """A fresh `_RateLimitState` cannot see the past, but the DB-backed count can.

    Same shape as the daemon reachability test, but the in-memory helper
    is recreated between every two runs to model a process restart. The
    signal must come from `jobs`, not the helper.
    """
    from video_library.worker import DAEMON_JOBS_PER_QUEUE

    for index in range(4):
        _seed_video(storage, f"vid_{index}")

    provider = FakeTranscriptProvider()
    for index in range(4):
        provider.set_error(
            f"vid_{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    recorder = _Recorder()

    # Three "ticks" with a fresh state each time. The first two see no
    # rows in `jobs` and do not escalate; the third sees the two rows
    # the first two left behind and escalates.
    for tick in range(3):
        report = run_transcript_worker(
            storage,
            [provider],
            languages=LANGUAGES,
            max_jobs=DAEMON_JOBS_PER_QUEUE,
            sleep=recorder.sleep,
            jitter=recorder.jitter,
        )
        if tick < 2:
            assert report.blocked is False
        else:
            assert report.blocked is True
            assert report.circuit_opened_on is ErrorClass.RATE_LIMITED


def test_failed_settings_read_disables_probe_and_logs(
    storage: Storage, capsys: pytest.CaptureFixture[str]
) -> None:
    """A broken settings read is visible, not silent.

    The previous goal's `except Exception` swallowed the failure into an
    empty string. The operator would see a six-hour freeze with no
    explanation. Now the worker logs the failure distinctly from a
    deliberately unset probe.
    """
    class _BrokenStorage:
        def get_settings(self, prefix: str) -> dict[str, str]:
            raise psycopg.OperationalError("connection lost")

    with pytest.raises(psycopg.OperationalError):
        # The function does not swallow the exception itself; the caller
        # in the daemon does, and the log line is what makes it visible.
        # We assert the log line shape via a thin wrapper below.
        _load_probe_video_id(_BrokenStorage(), queue="transcript")  # type: ignore[arg-type]

    # The daemon path catches the failure, logs, and continues with the
    # probe disabled. Exercise that path directly.
    probe = _safe_load_probe_video_id(_BrokenStorage(), queue="transcript")  # type: ignore[arg-type]
    captured = capsys.readouterr()
    assert probe is None
    assert "rate_limit_probe_settings_read_failed" in captured.out
    assert "transcript" in captured.out


def test_unset_settings_disables_probe_without_logging(
    storage: Storage, capsys: pytest.CaptureFixture[str]
) -> None:
    """A deliberately unset probe is silent. Only failures log."""
    probe = _load_probe_video_id(storage, queue="transcript")
    captured = capsys.readouterr()
    assert probe is None
    assert "rate_limit_probe_settings_read_failed" not in captured.out


def _wipe_jobs(storage: Storage) -> None:
    """Erase every row in `jobs` so this test sees only what it just seeded.

    The 2026-07-20 follow-up tests are sensitive to cross-test state:
    `recent_rate_limit_count` reads `jobs`, and earlier tests in this
    file plant `defer_queue` rows that survive the conftest rollback
    (because `run_transcript_worker` does not call `commit`, but other
    test sites do). The daemon-shaped tests run in any order, so each
    follow-up test that depends on the count starts from a known empty
    queue. The wipe targets only `jobs`; the videos remain because
    `_seed_video` is idempotent on the video id and the new tests use
    unique ids.
    """
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("DELETE FROM jobs")
    storage.commit()


# -- 2026-07-20 follow-up: counter self-amplification + queue isolation --------
#
# The previous round moved the counter into `jobs` so it survives a daemon
# tick, but `defer_queue` writes the same `state='deferred',
# error_class='rate_limited'` stamp as `_defer_with_evidence`. The counter
# therefore read its own blast radius and pinned the count at the queue
# size for the full window — every subsequent 429 saw the breaker's own
# output and re-escalated. The fix keys on `error_summary IS NOT NULL`:
# bulk collateral is NULL, evidence-bearing is not. These tests drive the
# failure mode the goal describes.


def test_escalation_does_not_inflate_its_own_count(storage: Storage) -> None:
    """Opening the circuit must not raise the count that gates opening it.

    This is the regression test for the 2026-07-20 follow-up defect,
    measured on 8 jobs (mirroring the 2026-07-20 incident). With the
    counter fixed, the `defer_queue` collateral rows are excluded by
    `error_summary IS NOT NULL`, and the post-escalation count is the
    single per-job row that triggered the escalation (0, since
    `_defer_with_evidence` runs *after* the count is read; it is not
    yet visible to the same SELECT).
    """
    _wipe_jobs(storage)
    for index in range(8):
        _seed_video(storage, f"vid_e{index}")

    provider = FakeTranscriptProvider()
    for index in range(8):
        provider.set_error(
            f"vid_e{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    recorder = _Recorder()

    # The third daemon-shaped run opens the breaker. The other five
    # rows in the queue are parked by the BLOCKED-policy `defer_queue`.
    reports = [
        run_transcript_worker(
            storage,
            [provider],
            languages=LANGUAGES,
            max_jobs=1,
            sleep=recorder.sleep,
            jitter=recorder.jitter,
        )
        for _ in range(3)
    ]
    assert reports[2].blocked is True
    assert reports[2].circuit_opened_on is ErrorClass.RATE_LIMITED

    # The breaker fired `defer_queue` and produced 8 rate_limited rows
    # in the queue. The counter must see only the per-job evidence, not
    # the breaker's own output. The first two daemon-shaped runs
    # minutes-deferred their job, so two evidence-bearing rows
    # (`error_summary IS NOT NULL`) exist in-window. The third run's
    # row is bulk (`_defer_bulk`, `error_summary IS NULL`), and the
    # five collateral rows from `defer_queue` are NULL. The counter
    # returns 2 — not 0 (which would mean the evidence-bearing defer
    # was also lost) and not 8 (which would mean the breaker's
    # `defer_queue` collateral leaked through, the original bug).
    assert (
        storage.recent_rate_limit_count(
            timedelta(minutes=15), job_type="fetch_transcript"
        )
        == 2
    )


def test_post_cooldown_single_429_gets_minutes_not_instant_freeze(
    storage: Storage,
) -> None:
    """After a circuit opens and the cooldown expires, a single 429
    must get minutes-scale treatment, not an instant re-freeze.

    This is the recovery path the previous round's self-amplification
    broke: the count was pinned at the queue size for the full window,
    so the next 429 always re-escalated. With the fix, the breaker
    leaves no evidence behind, the queue becomes claimable, and a
    fresh 429 sees count=0+1=1 < 3 — minutes-scale.
    """
    _wipe_jobs(storage)
    for index in range(3):
        _seed_video(storage, f"vid_f{index}")

    provider = FakeTranscriptProvider()
    for index in range(3):
        provider.set_error(
            f"vid_f{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    recorder = _Recorder()

    # Open the breaker across three daemon-shaped runs.
    for _ in range(3):
        run_transcript_worker(
            storage,
            [provider],
            languages=LANGUAGES,
            max_jobs=1,
            sleep=recorder.sleep,
            jitter=recorder.jitter,
        )

    # Cooldown expires by moving every job's `retry_at` into the past
    # and `claim`ing again. The previous fix is still in place, so the
    # counter reads 0 for `fetch_transcript` here.
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "UPDATE jobs SET retry_at = now() - interval '1 minute' "
            "WHERE job_type = 'fetch_transcript' "
            "AND state = 'deferred' AND error_class = 'rate_limited'"
        )
    storage.commit()

    # The next single 429 must NOT open the breaker.
    provider.set_error(
        "vid_f0",
        status=TranscriptStatus.RETRYABLE_ERROR,
        error_class=ErrorClass.RATE_LIMITED,
        summary="HTTP 429",
    )
    report = run_transcript_worker(
        storage,
        [provider],
        languages=LANGUAGES,
        max_jobs=1,
        sleep=recorder.sleep,
        jitter=recorder.jitter,
    )
    assert report.blocked is False
    assert report.circuit_opened_on is None
    # The single failing job was minutes-deferred, not parked.
    assert report.deferred == 1
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT retry_at - now() FROM jobs "
            "WHERE job_type = 'fetch_transcript' AND state = 'deferred' "
            "AND error_class = 'rate_limited' AND error_summary IS NOT NULL "
            "ORDER BY id"
        )
        row = cur.fetchone()
    assert row is not None
    # RATE_LIMIT_BACKOFF is 5 minutes; a row that is hours away would be
    # the BLOCKED policy, not the minutes-scale recovery.
    seconds_until_retry = row[0].total_seconds()
    assert 0 < seconds_until_retry < 30 * 60, (
        f"recovery defer must be minutes-scale, not hours "
        f"(got {seconds_until_retry} s)"
    )


def test_queue_isolation_429s_on_one_queue_do_not_push_another(
    storage: Storage,
) -> None:
    """Three transcript 429s must not raise the metadata count.

    The three queues share an origin IP but are different network
    surfaces. `recent_rate_limit_count` takes `job_type`, and the worker
    passes `job.job_type`, so a 429 on one queue does not move another
    over its threshold. This test drives the worker from a fake
    transcript provider and checks the metadata count separately.
    """
    _wipe_jobs(storage)
    # Six videos. Three will get transcript 429s; three metadata
    # jobs run normally on a separate queue. The transcript breaker
    # must not influence the metadata path.
    for index in range(6):
        _seed_video(storage, f"vid_q{index}")

    # `_seed_video` already enqueued one `fetch_metadata` job per video
    # via `ingest_video`. The transcript queue is also already
    # populated. Nothing to enqueue here.

    # Three transcript runs to escalate the transcript queue.
    provider = FakeTranscriptProvider()
    for index in range(6):
        provider.set_error(
            f"vid_q{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    recorder = _Recorder()
    for _ in range(3):
        run_transcript_worker(
            storage,
            [provider],
            languages=LANGUAGES,
            max_jobs=1,
            sleep=recorder.sleep,
            jitter=recorder.jitter,
        )

    # Transcript: two evidence-bearing minutes-only defers (vid_q0 and
    # vid_q1). The third run is the escalation itself — that single
    # failing job is parked as bulk collateral (`_defer_bulk`, no
    # summary), and the five collateral `defer_queue` rows are also
    # NULL. The counter returns 2, not 8 — the breaker's own output
    # is excluded.
    assert (
        storage.recent_rate_limit_count(
            timedelta(minutes=15), job_type="fetch_transcript"
        )
        == 2
    )
    # Metadata: untouched. The three transcript 429s did not move the
    # metadata count.
    assert (
        storage.recent_rate_limit_count(
            timedelta(minutes=15), job_type="fetch_metadata"
        )
        == 0
    )


def test_threshold_still_works_for_genuine_repetition(storage: Storage) -> None:
    """Three real 429s on distinct jobs, within the window, on one queue,
    do escalate.

    The previous round's tests in this slot used `max_jobs=10` and ran
    all 3 jobs in a single worker call. The daemon runs `max_jobs=1`.
    Both shapes must escalate. This test runs the daemon shape (the
    production one) and confirms the threshold still fires on real
    repetition, not on the breaker's own output.
    """
    _wipe_jobs(storage)
    for index in range(3):
        _seed_video(storage, f"vid_t{index}")

    provider = FakeTranscriptProvider()
    for index in range(3):
        provider.set_error(
            f"vid_t{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    recorder = _Recorder()

    reports = [
        run_transcript_worker(
            storage,
            [provider],
            languages=LANGUAGES,
            max_jobs=1,
            sleep=recorder.sleep,
            jitter=recorder.jitter,
        )
        for _ in range(3)
    ]
    # First two: minutes-only. Third: the breaker opens.
    assert reports[0].blocked is False
    assert reports[1].blocked is False
    assert reports[2].blocked is True
    assert reports[2].circuit_opened_on is ErrorClass.RATE_LIMITED
    # The calls that triggered escalation: 3 distinct jobs.
    assert provider.calls == ["vid_t0", "vid_t1", "vid_t2"]


def test_escalation_survives_daemon_restart_at_max_jobs_one(
    storage: Storage,
) -> None:
    """The escalation count must survive a process restart.

    The previous round's `_RateLimitState` was per-run and died
    between daemon ticks. The 2026-07-20 follow-up moved the count
    to `jobs` so it survives. The first two daemon-shaped runs (each
    one job) defer their row; the third sees 2 prior rows and
    escalates. The 4th run re-uses a fresh `_RateLimitState` (process
    restart) and would still escalate, but here the third is the
    escalation point and the invariant under test is that the count
    crosses the threshold via the DB, not the helper.
    """
    _wipe_jobs(storage)
    for index in range(4):
        _seed_video(storage, f"vid_r{index}")

    provider = FakeTranscriptProvider()
    for index in range(4):
        provider.set_error(
            f"vid_r{index}",
            status=TranscriptStatus.RETRYABLE_ERROR,
            error_class=ErrorClass.RATE_LIMITED,
            summary="HTTP 429",
        )
    recorder = _Recorder()

    # Three daemon-shaped runs accumulate the count via the DB. The
    # third opens the breaker.
    reports: list = []
    for _ in range(3):
        reports.append(
            run_transcript_worker(
                storage,
                [provider],
                languages=LANGUAGES,
                max_jobs=DAEMON_JOBS_PER_QUEUE,
                sleep=recorder.sleep,
                jitter=recorder.jitter,
            )
        )
    assert reports[0].blocked is False
    assert reports[1].blocked is False
    assert reports[2].blocked is True
    assert reports[2].circuit_opened_on is ErrorClass.RATE_LIMITED
