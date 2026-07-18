"""Database-backed contracts for immutable ingest history and managed sources."""

from __future__ import annotations

import shutil
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest

from video_library import db
from video_library.fakes import FakeDiscoveryProvider
from video_library.models import DiscoveredVideo, ErrorClass, SourceType
from video_library.protocols import DiscoveryError
from video_library.reads import (
    get_ingest_submission,
    list_ingest_history,
    list_sources,
    source_sync_history,
)
from video_library.services import (
    SourceSyncInProgress,
    add_source,
    enqueue_due_source_syncs,
    ingest_refs,
    normalize_channel_ref,
    rerun_source,
    rerun_video,
    sync_source,
)
from video_library.storage import Storage

pytestmark = pytest.mark.postgres


def _video(ref: str) -> DiscoveredVideo:
    return DiscoveredVideo(youtube_video_id=ref, title=f"Title {ref}")


def test_fresh_migration_and_truthful_legacy_backfill(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    """Existing identities become explicit legacy records, never claimed input."""
    migration_dir = tmp_path / "migrations"
    migration_dir.mkdir()
    for migration in sorted(db.MIGRATIONS_DIR.glob("000[1-4]_*.sql")):
        shutil.copy(migration, migration_dir / migration.name)

    try:
        db.reset(conn)
        db.migrate(conn, directory=migration_dir)
        storage = Storage(conn)
        video_id, _ = storage.upsert_video(_video("aaaaaaaaaaa"))
        source_id = storage.upsert_playlist(
            youtube_ref="PL_existing", source_type=SourceType.PLAYLIST
        )
        storage.upsert_membership(playlist_id=source_id, video_id=video_id)
        conn.commit()

        for migration in sorted(db.MIGRATIONS_DIR.glob("000[5-6]_*.sql")):
            shutil.copy(migration, migration_dir / migration.name)
        assert db.migrate(conn, directory=migration_dir) == ["0005", "0006"]

        with conn.cursor() as cur:
            cur.execute(
                "SELECT raw_input, canonical_url, is_legacy FROM ingest_submissions ORDER BY id"
            )
            rows = cur.fetchall()
        assert rows == [
            (
                "legacy video aaaaaaaaaaa",
                "https://www.youtube.com/watch?v=aaaaaaaaaaa",
                True,
            ),
            (
                "legacy source PL_existing",
                "https://www.youtube.com/playlist?list=PL_existing",
                True,
            ),
        ]
    finally:
        db.reset(conn)
        db.migrate(conn)
        conn.commit()


def test_ingest_records_original_and_canonical_items_and_history_search(
    storage: Storage, conn: psycopg.Connection
) -> None:
    raw = "https://youtu.be/aaaaaaaaaaa?feature=shared"
    ingest_refs(storage, [raw])
    ingest_refs(storage, ["bbbbbbbbbbb"])

    history = list_ingest_history(conn, q="aaaaaaaaaaa", limit=10)
    assert [row["raw_input"] for row in history] == [raw]
    detail = get_ingest_submission(conn, history[0]["id"])
    assert detail is not None
    assert detail["items"] == [
        {
            "id": detail["items"][0]["id"],
            "submission_id": detail["id"],
            "raw_item_ref": raw,
            "input_kind": "video",
            "canonical_url": "https://www.youtube.com/watch?v=aaaaaaaaaaa",
            "video_id": detail["items"][0]["video_id"],
            "playlist_id": None,
            "status": "queued",
            "failure_summary": None,
            "created_at": detail["items"][0]["created_at"],
            "youtube_video_id": "aaaaaaaaaaa",
            "video_title": None,
            "source_ref": None,
            "source_title": None,
        }
    ]
    newest = list_ingest_history(conn, limit=1)
    assert newest[0]["raw_input"] == "bbbbbbbbbbb"
    storage.set_video_metadata(
        detail["items"][0]["video_id"],
        title="History search title",
        channel_title=None,
        channel_id=None,
    )
    assert [row["id"] for row in list_ingest_history(conn, q="search title", limit=10)] == [
        detail["id"]
    ]


def test_reruns_are_append_only_and_do_not_bypass_active_jobs(storage: Storage) -> None:
    ingest_refs(storage, ["aaaaaaaaaaa"])
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT id FROM videos WHERE youtube_video_id = 'aaaaaaaaaaa'")
        video_id = cur.fetchone()[0]
        cur.execute("SELECT id FROM playlists WHERE youtube_ref = 'link_list:default'")
        source_id = cur.fetchone()[0]

    transcript_job = storage.claim(job_type="fetch_transcript", owner="test")
    assert transcript_job is not None
    storage.defer(
        transcript_job.id,
        retry_in=timedelta(minutes=5),
        error_class=ErrorClass.RATE_LIMITED,
    )
    video_rerun = rerun_video(storage, video_id)
    source_rerun = rerun_source(storage, source_id)
    assert video_rerun.status == "already_active"
    assert video_rerun.queued is False
    assert source_rerun.status == "queued"

    second_source_rerun = rerun_source(storage, source_id, rerun_of_submission_id=source_rerun.submission_id)
    assert second_source_rerun.status == "already_active"
    assert second_source_rerun.queued is False
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT count(*) FROM ingest_submissions")
        assert cur.fetchone() == (4,)
        cur.execute(
            "SELECT rerun_of_id FROM ingest_submissions WHERE id = %s",
            (second_source_rerun.submission_id,),
        )
        assert cur.fetchone() == (source_rerun.submission_id,)


def test_channel_handle_normalization_fake_sync_and_source_projection(
    storage: Storage, conn: psycopg.Connection
) -> None:
    assert normalize_channel_ref("https://www.youtube.com/@Video_Library") == "@video_library"
    provider = FakeDiscoveryProvider()
    provider.set_playlist("@video_library", [_video("aaaaaaaaaaa")])
    source_id = add_source(
        storage,
        ref="https://www.youtube.com/@Video_Library",
        source_type=SourceType.CHANNEL,
        title="Video Library",
    )
    sync_source(storage, provider, playlist_id=source_id, playlist_ref="@video_library")

    rows = list_sources(conn, q="Library", limit=10)
    assert rows[0]["id"] == source_id
    assert rows[0]["source_type"] == "channel"
    assert rows[0]["canonical_url"] == "https://www.youtube.com/@video_library/videos"
    assert (rows[0]["latest_seen"], rows[0]["latest_already_present"]) == (1, 0)
    assert provider.calls == [("@video_library", None)]


def test_source_sync_lock_excludes_a_second_connection(
    storage: Storage, migrated_dsn: str
) -> None:
    source_id = add_source(storage, ref="PL_locked", source_type=SourceType.PLAYLIST)
    provider = FakeDiscoveryProvider()
    provider.set_playlist("PL_locked", [])
    sync_source(storage, provider, playlist_id=source_id, playlist_ref="PL_locked")

    with psycopg.connect(migrated_dsn) as other:
        with pytest.raises(SourceSyncInProgress):
            sync_source(
                Storage(other),
                provider,
                playlist_id=source_id,
                playlist_ref="PL_locked",
            )


def test_failed_source_sync_is_visible_in_source_state_and_history(
    storage: Storage, conn: psycopg.Connection
) -> None:
    class FailingProvider:
        name = "failing"

        def list_playlist(self, playlist_ref: str, cursor: str | None = None) -> None:
            raise DiscoveryError(self.name, ErrorClass.NETWORK)

    source_id = add_source(storage, ref="PL_failure", source_type=SourceType.PLAYLIST)
    with pytest.raises(DiscoveryError):
        sync_source(
            storage,
            FailingProvider(),  # type: ignore[arg-type]
            playlist_id=source_id,
            playlist_ref="PL_failure",
        )
    rows = list_sources(conn, limit=10)
    source = next(row for row in rows if row["id"] == source_id)
    assert source["last_error"] == "failing: network"
    assert source_sync_history(conn, source_id)[0]["error_class"] == "network"


def test_due_source_timer_only_enqueues_and_advances_schedule(
    storage: Storage, conn: psycopg.Connection
) -> None:
    source_id = add_source(storage, ref="PL_due_source", source_type=SourceType.PLAYLIST)
    storage.set_source_schedule(source_id, None)

    due, queued = enqueue_due_source_syncs(storage)
    assert (due, queued) == (1, 1)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT next_scheduled_at > now() FROM playlists WHERE id = %s", (source_id,)
        )
        assert cur.fetchone() == (True,)
        cur.execute(
            "SELECT job_type, subject_id FROM jobs WHERE job_type = 'sync_source'"
        )
        assert cur.fetchone() == ("sync_source", source_id)

    storage.set_source_schedule(source_id, None)
    assert enqueue_due_source_syncs(storage) == (1, 0)
