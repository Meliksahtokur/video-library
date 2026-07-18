"""Database-backed tests for provider-neutral source synchronization."""

from __future__ import annotations

import psycopg
import pytest

from video_library.fakes import FakeDiscoveryProvider
from video_library.models import DiscoveredVideo, DiscoveryPage, SourceType, SyncReport
from video_library.protocols import DiscoveryProvider
from video_library.services import add_source, sync_source
from video_library.storage import Storage

pytestmark = pytest.mark.postgres


def _video(video_id: str) -> DiscoveredVideo:
    return DiscoveredVideo(youtube_video_id=video_id, title=f"Title {video_id}")


def _count(conn: psycopg.Connection, table: str) -> int:
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 - fixed test literals
        row = cur.fetchone()
        assert row is not None
        return row[0]


def _source(storage: Storage, ref: str = "PL_source") -> int:
    return add_source(storage, ref=ref, source_type=SourceType.PLAYLIST)


def test_fake_provider_implements_the_discovery_contract() -> None:
    assert isinstance(FakeDiscoveryProvider(), DiscoveryProvider)


def test_repeat_scan_reports_new_and_already_present_without_duplicate_work(
    storage: Storage,
    conn: psycopg.Connection,
) -> None:
    playlist_ref = "PL_source"
    playlist_id = _source(storage, playlist_ref)
    provider = FakeDiscoveryProvider()
    provider.set_playlist(playlist_ref, [_video("vid_a"), _video("vid_b")])

    first = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)
    assert first == SyncReport(seen=2, new=2, already_present=0, removed=0)

    provider.set_playlist(
        playlist_ref,
        [_video("vid_a"), _video("vid_b"), _video("vid_c")],
    )
    second = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    assert second == SyncReport(seen=3, new=1, already_present=2, removed=0)
    assert _count(conn, "videos") == 3
    assert _count(conn, "playlist_videos") == 3
    # Two jobs per new video: fetch_transcript + fetch_metadata.
    assert _count(conn, "jobs") == 6


def test_known_video_is_already_present_when_first_seen_in_another_source(
    storage: Storage,
    conn: psycopg.Connection,
) -> None:
    provider = FakeDiscoveryProvider()
    first_ref = "PL_first"
    second_ref = "PL_second"
    provider.set_playlist(first_ref, [_video("vid_a")])
    provider.set_playlist(second_ref, [_video("vid_a")])

    sync_source(storage, provider, playlist_id=_source(storage, first_ref), playlist_ref=first_ref)
    report = sync_source(
        storage,
        provider,
        playlist_id=_source(storage, second_ref),
        playlist_ref=second_ref,
    )

    assert report == SyncReport(seen=1, new=0, already_present=1, removed=0)
    assert _count(conn, "videos") == 1
    assert _count(conn, "playlist_videos") == 2
    # One new video: fetch_transcript + fetch_metadata.
    assert _count(conn, "jobs") == 2


def test_complete_scan_marks_only_newly_absent_memberships_removed(
    storage: Storage,
    conn: psycopg.Connection,
) -> None:
    playlist_ref = "PL_source"
    playlist_id = _source(storage, playlist_ref)
    provider = FakeDiscoveryProvider()
    provider.set_playlist(playlist_ref, [_video("vid_a"), _video("vid_b")])
    sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    provider.set_playlist(playlist_ref, [_video("vid_a")])
    first = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)
    second = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    assert first == SyncReport(seen=1, new=0, already_present=1, removed=1)
    assert second == SyncReport(seen=1, new=0, already_present=1, removed=0)
    assert _count(conn, "videos") == 2


def test_overlapping_pages_count_each_video_identity_once(
    storage: Storage,
    conn: psycopg.Connection,
) -> None:
    playlist_ref = "PL_source"
    playlist_id = _source(storage, playlist_ref)
    provider = FakeDiscoveryProvider()
    provider.set_pages(
        playlist_ref,
        [
            DiscoveryPage(videos=[_video("vid_a")], cursor="page2"),
            DiscoveryPage(videos=[_video("vid_a"), _video("vid_b")]),
        ],
    )

    report = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    assert report == SyncReport(seen=2, new=2, already_present=0, removed=0)
    assert _count(conn, "videos") == 2
    # Two new videos, two jobs each: fetch_transcript + fetch_metadata.
    assert _count(conn, "jobs") == 4
    assert provider.calls == [(playlist_ref, None), (playlist_ref, "page2")]


def test_partial_scan_does_not_treat_unseen_memberships_as_removed(
    storage: Storage,
    conn: psycopg.Connection,
) -> None:
    playlist_ref = "PL_source"
    playlist_id = _source(storage, playlist_ref)
    provider = FakeDiscoveryProvider()
    provider.set_playlist(playlist_ref, [_video("vid_a"), _video("vid_b")])
    sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    provider.set_pages(
        playlist_ref,
        [
            DiscoveryPage(videos=[_video("vid_a")], cursor="page2"),
            DiscoveryPage(videos=[_video("vid_b")]),
        ],
    )
    report = sync_source(
        storage,
        provider,
        playlist_id=playlist_id,
        playlist_ref=playlist_ref,
        max_pages=1,
    )

    assert report == SyncReport(seen=1, new=0, already_present=1, removed=0)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM playlist_videos WHERE state = 'present'")
        assert cur.fetchone() == (2,)
        cur.execute(
            """
            SELECT seen_count, new_count, already_present_count, removed_count, cursor
              FROM sync_runs
             ORDER BY id DESC
             LIMIT 1
            """
        )
        assert cur.fetchone() == (1, 0, 1, 0, "page2")


def test_max_pages_is_validated_before_the_provider_is_called(storage: Storage) -> None:
    provider = FakeDiscoveryProvider()

    with pytest.raises(ValueError, match="max_pages must be at least 1"):
        sync_source(
            storage,
            provider,
            playlist_id=_source(storage),
            playlist_ref="PL_source",
            max_pages=0,
        )

    assert provider.calls == []
