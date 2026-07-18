"""Playlist sync jobs bridge discovery into the existing ingestion pipeline."""

from __future__ import annotations

import psycopg
import pytest

from video_library.fakes import FakeDiscoveryProvider
from video_library.models import DiscoveredVideo
from video_library.services import queue_source_sync
from video_library.storage import Storage
from video_library.worker import run_source_sync_worker

pytestmark = pytest.mark.postgres


def test_playlist_job_discovers_videos_and_enqueues_the_cheap_jobs(
    storage: Storage, conn: psycopg.Connection
) -> None:
    playlist_ref = "PLaVnBFBK4PI4"
    playlist_id, queued = queue_source_sync(storage, playlist_ref)
    assert queued
    provider = FakeDiscoveryProvider()
    provider.set_playlist(
        playlist_ref,
        [
            DiscoveredVideo(youtube_video_id="aaaaaaaaaaa", position=1),
            DiscoveredVideo(youtube_video_id="bbbbbbbbbbb", position=2),
        ],
    )

    report = run_source_sync_worker(storage, provider, max_jobs=1)

    assert (report.claimed, report.stored, report.failed) == (1, 2, 0)
    assert provider.calls == [(playlist_ref, None)]
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM playlist_videos WHERE playlist_id = %s", (playlist_id,))
        assert cur.fetchone() == (2,)
        cur.execute(
            "SELECT job_type, count(*) FROM jobs GROUP BY job_type ORDER BY job_type"
        )
        assert cur.fetchall() == [
            ("fetch_metadata", 2),
            ("fetch_transcript", 2),
            ("sync_source", 1),
        ]
