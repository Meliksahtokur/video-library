"""The supervised worker loop and its PostgreSQL heartbeat."""

from __future__ import annotations

import time
from collections.abc import Generator
from threading import Event

import psycopg
import pytest

from video_library import db
from video_library.fakes import FakeLlmProvider, FakeTranscriptProvider, segments
from video_library.models import (
    DiscoveredVideo,
    ErrorClass,
    MetadataResult,
    SourceType,
    TranscriptResult,
    TranscriptStatus,
    VideoState,
)
from video_library.services import add_source, ingest_video
from video_library.storage import Storage
from video_library.worker import run_daemon, run_enrichment_worker

pytestmark = pytest.mark.postgres


@pytest.fixture(autouse=True)
def _reset_committed_daemon_state(
    conn: psycopg.Connection,
) -> Generator[None]:
    """Daemon commits are real, so rebuild the test schema after each test."""
    yield
    db.reset(conn)
    db.migrate(conn)
    conn.commit()


class _FakeMetadataProvider:
    name = "fake_metadata"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def fetch(self, youtube_id: str) -> MetadataResult:
        self.calls.append(youtube_id)
        return MetadataResult(
            status=TranscriptStatus.NOT_FOUND,
            provider=self.name,
            error_class=ErrorClass.NOT_AVAILABLE,
        )


class _Recorder:
    def __init__(self, stop_event: Event | None = None) -> None:
        self.sleeps: list[float] = []
        self._stop_event = stop_event

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        if self._stop_event is not None:
            self._stop_event.set()

    def jitter(self, low: float, high: float) -> float:
        return (low + high) / 2


def _seed_video(storage: Storage, youtube_id: str = "daemon_video") -> int:
    playlist_id = add_source(storage, ref="PL_daemon", source_type=SourceType.PLAYLIST)
    video_id, created = ingest_video(
        storage,
        DiscoveredVideo(youtube_video_id=youtube_id),
        playlist_id=playlist_id,
    )
    assert created
    return video_id


def _llm_output() -> dict:
    return {
        "title": "Daemon test",
        "summary_short": "A bounded daemon pass.",
        "learning_document": "## Worker\n\nThe queue pass completed.",
        "sections": [{"start_ms": 0, "end_ms": 5_000, "gist": "g", "topics": []}],
        "topics": [],
        "entities": [],
        "keywords": [],
        "content_type": "talk",
        "level": "beginner",
        "purpose": ["learning"],
        "language": "en",
    }


def test_one_daemon_cycle_processes_due_work_and_commits(
    storage: Storage, migrated_dsn: str
) -> None:
    _seed_video(storage)
    transcripts = FakeTranscriptProvider()
    transcripts.set_found("daemon_video", segments("bounded work"))
    metadata = _FakeMetadataProvider()
    llm = FakeLlmProvider(_llm_output())

    def stop_after_active_cycle() -> bool:
        rows = storage.read_heartbeats()
        return bool(rows and rows[0]["note"] == "active")

    run_daemon(
        storage,
        providers=[transcripts],
        llm=llm,
        metadata_provider=metadata,
        worker_id="daemon-one",
        poll_interval=5,
        jitter=lambda low, high: (low + high) / 2,
        sleep=lambda _seconds: None,
        stop=stop_after_active_cycle,
    )

    assert transcripts.calls == ["daemon_video"]
    assert metadata.calls == ["daemon_video"]
    assert len(llm.calls) == 1

    # A second connection is the proof that both work and heartbeat crossed the
    # transaction boundary rather than merely being visible to the worker itself.
    with psycopg.connect(migrated_dsn) as observer, observer.cursor() as cur:
        cur.execute("SELECT count(*) FROM transcripts")
        assert cur.fetchone() == (1,)
        cur.execute("SELECT count(*) FROM artifacts")
        assert cur.fetchone() == (1,)
        cur.execute("SELECT queue, note FROM worker_heartbeats WHERE worker_id = 'daemon-one'")
        assert cur.fetchone() == (None, "stopped")


def test_long_enrichment_claim_is_visible_and_emits_lifecycle_logs(
    storage: Storage,
    migrated_dsn: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    video_id = _seed_video(storage)
    storage.save_transcript(
        video_id=video_id,
        result=TranscriptResult(
            status=TranscriptStatus.FOUND,
            provider="daemon-test",
            language="en",
            is_generated=False,
            segments=segments("visible running claim"),
        ),
    )
    storage.advance_video_state(video_id, VideoState.TRANSCRIPT_READY)
    storage.advance_video_state(video_id, VideoState.ENRICHMENT_PENDING)
    storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)
    observed_states: list[str] = []

    def observe_committed_claim(_job: object) -> None:
        with psycopg.connect(migrated_dsn) as observer, observer.cursor() as cur:
            cur.execute(
                "SELECT state::text FROM jobs WHERE job_type = 'enrich_video' "
                "ORDER BY id DESC LIMIT 1"
            )
            row = cur.fetchone()
            assert row is not None
            observed_states.append(row[0])

    run_enrichment_worker(
        storage,
        FakeLlmProvider(_llm_output()),
        max_jobs=1,
        commit=storage.commit,
        on_job_start=observe_committed_claim,
    )

    assert observed_states == ["running"]
    logs = capsys.readouterr().out
    assert "event=job_started queue=enrich_video" in logs
    assert "provider=fake_llm model=fake-model-1" in logs
    assert "event=job_finished queue=enrich_video" in logs
    assert "state=succeeded" in logs


def test_empty_daemon_cycle_requests_sleep(storage: Storage) -> None:
    stop_event = Event()
    recorder = _Recorder(stop_event)
    transcripts = FakeTranscriptProvider()
    metadata = _FakeMetadataProvider()
    llm = FakeLlmProvider(_llm_output())

    run_daemon(
        storage,
        providers=[transcripts],
        llm=llm,
        metadata_provider=metadata,
        worker_id="daemon-idle",
        poll_interval=7,
        jitter=recorder.jitter,
        sleep=recorder.sleep,
        stop=stop_event,
    )

    assert recorder.sleeps == [7.0]
    assert transcripts.calls == []
    assert metadata.calls == []
    assert llm.calls == []


def test_heartbeat_upsert_round_trip_updates_without_duplication(storage: Storage) -> None:
    storage.upsert_heartbeat("worker-a", queue="transcript", note="polling")
    storage.commit()
    first = storage.read_heartbeats()
    assert len(first) == 1

    time.sleep(0.01)
    storage.upsert_heartbeat("worker-a", queue="metadata", note="processed")
    storage.commit()
    second = storage.read_heartbeats()

    assert len(second) == 1
    assert second[0]["worker_id"] == "worker-a"
    assert (second[0]["queue"], second[0]["note"]) == ("metadata", "processed")
    assert second[0]["last_seen_at"] > first[0]["last_seen_at"]


def test_blocked_queue_is_deferred_then_daemon_backs_off(storage: Storage) -> None:
    _seed_video(storage, "daemon_blocked")
    _seed_video(storage, "daemon_parked")
    transcripts = FakeTranscriptProvider()
    transcripts.set_error(
        "daemon_blocked",
        status=TranscriptStatus.RETRYABLE_ERROR,
        error_class=ErrorClass.BLOCKED,
    )
    metadata = _FakeMetadataProvider()
    stop_event = Event()
    recorder = _Recorder()

    def stop_on_idle_sleep(seconds: float) -> None:
        recorder.sleep(seconds)
        if seconds == 9:
            stop_event.set()

    run_daemon(
        storage,
        providers=[transcripts],
        llm=FakeLlmProvider(_llm_output()),
        metadata_provider=metadata,
        worker_id="daemon-blocked",
        poll_interval=9,
        jitter=recorder.jitter,
        sleep=stop_on_idle_sleep,
        stop=stop_event,
    )

    assert transcripts.calls == ["daemon_blocked"]
    assert metadata.calls == ["daemon_blocked", "daemon_parked"]
    assert recorder.sleeps == [6.0, 6.0, 6.0, 9.0]
    with storage._conn.cursor() as cur:  # noqa: SLF001 - assert the circuit's stored truth
        cur.execute(
            "SELECT count(*) FROM jobs WHERE job_type = 'fetch_transcript' AND state = 'deferred'"
        )
        assert cur.fetchone() == (2,)
