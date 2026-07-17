"""The Phase 1 exit gate: reprocessing the same subject creates no duplicate.

These tests run against a real PostgreSQL, on purpose. The claim under test is
that the *constraints* prevent duplicates — a fake store could satisfy every
assertion here while the shipped schema let duplicates straight in.
"""

from __future__ import annotations

import psycopg
import pytest

from video_library.fakes import FakeDiscoveryProvider, segments
from video_library.models import (
    DiscoveredVideo,
    DiscoveryPage,
    ErrorClass,
    SourceType,
    TaxonomyAxis,
    TranscriptResult,
    TranscriptStatus,
    normalize_name,
    transcript_hash,
)
from video_library.services import (
    FETCH_TRANSCRIPT,
    SUBJECT_VIDEO,
    SourceRefError,
    add_source,
    sync_source,
    uploads_playlist_ref,
)
from video_library.storage import Storage

pytestmark = pytest.mark.postgres


def _count(conn: psycopg.Connection, table: str) -> int:
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 - fixed test literals
        row = cur.fetchone()
        assert row is not None
        return row[0]


def _video(video_id: str = "vid_a", **kwargs) -> DiscoveredVideo:
    return DiscoveredVideo(youtube_video_id=video_id, title="A title", **kwargs)


# -- videos and membership --------------------------------------------------


def test_same_video_in_two_playlists_is_one_row(storage: Storage, conn: psycopg.Connection) -> None:
    """FR-001: identity is the video, not the membership."""
    first = storage.upsert_playlist(youtube_ref="PL_one", source_type=SourceType.PLAYLIST)
    second = storage.upsert_playlist(youtube_ref="PL_two", source_type=SourceType.PLAYLIST)

    video_id, created_first = storage.upsert_video(_video())
    again_id, created_again = storage.upsert_video(_video())

    assert video_id == again_id
    assert created_first is True
    assert created_again is False

    storage.upsert_membership(playlist_id=first, video_id=video_id)
    storage.upsert_membership(playlist_id=second, video_id=video_id)

    assert _count(conn, "videos") == 1
    assert _count(conn, "playlist_videos") == 2


def test_re_adding_the_same_membership_does_not_duplicate(storage: Storage, conn: psycopg.Connection) -> None:
    playlist = storage.upsert_playlist(youtube_ref="PL_one", source_type=SourceType.PLAYLIST)
    video_id, _ = storage.upsert_video(_video())

    assert storage.upsert_membership(playlist_id=playlist, video_id=video_id) is True
    assert storage.upsert_membership(playlist_id=playlist, video_id=video_id) is False
    assert _count(conn, "playlist_videos") == 1


def test_removed_membership_keeps_the_video_and_can_return(storage: Storage, conn: psycopg.Connection) -> None:
    """FR-002: leaving a playlist is a membership state, never a deletion."""
    playlist = storage.upsert_playlist(youtube_ref="PL_one", source_type=SourceType.PLAYLIST)
    video_id, _ = storage.upsert_video(_video())
    storage.upsert_membership(playlist_id=playlist, video_id=video_id)

    removed = storage.mark_absent_memberships_removed(playlist_id=playlist, present_video_ids=[])
    assert removed == 1
    assert _count(conn, "videos") == 1

    with conn.cursor() as cur:
        cur.execute("SELECT state FROM playlist_videos WHERE video_id = %s", (video_id,))
        assert cur.fetchone()[0] == "removed"  # type: ignore[index]

    # The video comes back to the playlist later; the same row revives.
    storage.upsert_membership(playlist_id=playlist, video_id=video_id)
    with conn.cursor() as cur:
        cur.execute("SELECT state FROM playlist_videos WHERE video_id = %s", (video_id,))
        assert cur.fetchone()[0] == "present"  # type: ignore[index]
    assert _count(conn, "playlist_videos") == 1


def test_upsert_video_does_not_erase_known_fields_with_nulls(storage: Storage, conn: psycopg.Connection) -> None:
    """A flat-playlist scan returns less metadata than the API. It must not overwrite."""
    storage.upsert_video(_video(channel_title="Rich Channel", duration_ms=120_000))
    storage.upsert_video(DiscoveredVideo(youtube_video_id="vid_a"))

    with conn.cursor() as cur:
        cur.execute("SELECT title, channel_title, duration_ms FROM videos")
        assert cur.fetchone() == ("A title", "Rich Channel", 120_000)


# -- source normalization ---------------------------------------------------


def test_channel_and_its_uploads_playlist_are_one_source(storage: Storage, conn: psycopg.Connection) -> None:
    """UC... and UU... address the same videos; two rows would be one source lying twice."""
    channel = "UC" + "a" * 22
    uploads = "UU" + "a" * 22

    first = add_source(storage, ref=channel, source_type=SourceType.CHANNEL)
    second = add_source(storage, ref=uploads, source_type=SourceType.CHANNEL)

    assert first == second
    assert _count(conn, "playlists") == 1


def test_uploads_playlist_ref_rejects_what_it_cannot_normalize() -> None:
    with pytest.raises(SourceRefError):
        uploads_playlist_ref("not-a-real-ref")


def test_uploads_playlist_ref_passes_playlists_through() -> None:
    assert uploads_playlist_ref("PLabc123") == "PLabc123"


# -- transcripts ------------------------------------------------------------


def _found(*texts: str) -> TranscriptResult:
    return TranscriptResult(
        status=TranscriptStatus.FOUND,
        provider="fake_transcript",
        provider_version="test",
        language="en",
        is_generated=True,
        segments=segments(*(texts or ("hello world", "second line"))),
    )


def test_saving_the_same_transcript_twice_creates_one_row(storage: Storage, conn: psycopg.Connection) -> None:
    video_id, _ = storage.upsert_video(_video())
    result = _found()

    first_id, created_first = storage.save_transcript(video_id=video_id, result=result)
    second_id, created_second = storage.save_transcript(video_id=video_id, result=result)

    assert first_id == second_id
    assert created_first is True
    assert created_second is False
    assert _count(conn, "transcripts") == 1


def test_a_changed_transcript_is_a_new_row(storage: Storage, conn: psycopg.Connection) -> None:
    """A re-transcription that says something different is a different transcript."""
    video_id, _ = storage.upsert_video(_video())
    storage.save_transcript(video_id=video_id, result=_found("hello world"))
    storage.save_transcript(video_id=video_id, result=_found("something else"))

    assert _count(conn, "transcripts") == 2


def test_transcript_hash_ignores_segment_boundaries() -> None:
    """Two providers splitting the same words differently mean the same thing.

    If this were false, the fallback provider would trigger a second LLM call for
    a transcript we already summarized.
    """
    split_one = segments("hello world", "second line")
    split_two = segments("hello", "world second", "line")

    assert transcript_hash(split_one) == transcript_hash(split_two)


def test_transcript_hash_ignores_whitespace_but_not_wording() -> None:
    assert transcript_hash(segments("hello   world")) == transcript_hash(segments("hello world"))
    assert transcript_hash(segments("hello world")) != transcript_hash(segments("hello worlds"))


def test_transcript_segments_survive_the_round_trip(storage: Storage) -> None:
    """Timestamps are the evidence the summary cites; they must come back exact."""
    video_id, _ = storage.upsert_video(_video())
    result = _found()
    transcript_id, _ = storage.save_transcript(video_id=video_id, result=result)

    assert storage.get_transcript_segments(transcript_id) == result.segments


def test_a_found_transcript_without_segments_is_rejected() -> None:
    with pytest.raises(ValueError, match="must carry segments"):
        TranscriptResult(
            status=TranscriptStatus.FOUND,
            provider="fake",
            language="en",
            is_generated=True,
            segments=[],
        )


def test_an_error_result_must_be_classified() -> None:
    """An unclassified failure is how a block gets retried into a ban."""
    with pytest.raises(ValueError, match="error_class"):
        TranscriptResult(status=TranscriptStatus.RETRYABLE_ERROR, provider="fake")


# -- artifacts and the LLM cache -------------------------------------------


def test_the_same_input_hash_does_not_create_a_second_artifact(storage: Storage, conn: psycopg.Connection) -> None:
    """FR-005: the cache key is the provenance, and it is enforced by the constraint."""
    video_id, _ = storage.upsert_video(_video())
    kwargs = dict(
        video_id=video_id,
        artifact_type="summary",
        input_hash="hash_one",
        model="m1",
        provider="fake_llm",
        prompt_version="p1",
        schema_version="s1",
        taxonomy_version="v1",
        output={"summary_short": "..."},
    )

    first_id, created_first = storage.save_artifact(**kwargs)  # type: ignore[arg-type]
    second_id, created_second = storage.save_artifact(**kwargs)  # type: ignore[arg-type]

    assert first_id == second_id
    assert created_first is True
    assert created_second is False
    assert _count(conn, "artifacts") == 1


def test_a_new_prompt_version_earns_a_new_artifact(storage: Storage, conn: psycopg.Connection) -> None:
    """Changing the prompt changes the answer, so the cache must miss."""
    video_id, _ = storage.upsert_video(_video())
    kwargs = dict(
        video_id=video_id,
        artifact_type="summary",
        input_hash="hash_one",
        model="m1",
        provider="fake_llm",
        schema_version="s1",
        taxonomy_version="v1",
        output={},
    )

    storage.save_artifact(prompt_version="p1", **kwargs)  # type: ignore[arg-type]
    storage.save_artifact(prompt_version="p2", **kwargs)  # type: ignore[arg-type]

    assert _count(conn, "artifacts") == 2


# -- taxonomy governance ----------------------------------------------------


def _seed_node(conn: psycopg.Connection, node_id: str = "topic_ai") -> str:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO taxonomy_nodes (id, axis, slug, name, taxonomy_version)
            VALUES (%s, 'topic', %s, 'AI', 'v1')
            """,
            (node_id, node_id),
        )
    return node_id


def test_an_invented_taxonomy_id_cannot_be_persisted(storage: Storage, conn: psycopg.Connection) -> None:
    """FR-006/007: the foreign key IS the allowlist."""
    node_id = _seed_node(conn)
    video_id, _ = storage.upsert_video(_video())
    artifact_id, _ = storage.save_artifact(
        video_id=video_id,
        artifact_type="summary",
        input_hash="h",
        model="m1",
        provider="fake_llm",
        prompt_version="p1",
        schema_version="s1",
        taxonomy_version="v1",
        output={},
    )

    assert storage.link_taxonomy(
        video_id=video_id, artifact_id=artifact_id, taxonomy_node_id=node_id
    )

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        storage.link_taxonomy(
            video_id=video_id,
            artifact_id=artifact_id,
            taxonomy_node_id="topic_hallucinated_by_the_model",
        )


def test_linking_the_same_node_twice_creates_one_row(storage: Storage, conn: psycopg.Connection) -> None:
    node_id = _seed_node(conn)
    video_id, _ = storage.upsert_video(_video())
    artifact_id, _ = storage.save_artifact(
        video_id=video_id,
        artifact_type="summary",
        input_hash="h",
        model="m1",
        provider="fake_llm",
        prompt_version="p1",
        schema_version="s1",
        taxonomy_version="v1",
        output={},
    )

    assert storage.link_taxonomy(
        video_id=video_id, artifact_id=artifact_id, taxonomy_node_id=node_id
    ) is True
    assert storage.link_taxonomy(
        video_id=video_id, artifact_id=artifact_id, taxonomy_node_id=node_id
    ) is False
    assert _count(conn, "video_taxonomy") == 1


def test_the_same_proposal_from_many_videos_merges_into_one_review_row(
    storage: Storage, conn: psycopg.Connection
) -> None:
    """One video must not open a category, and 30 videos must not queue 30 copies."""
    for _ in range(3):
        storage.record_proposal(
            taxonomy_version="v1",
            axis=TaxonomyAxis.TOPIC,
            proposed_name="Durable Execution",
        )

    assert _count(conn, "taxonomy_proposals") == 1
    with conn.cursor() as cur:
        cur.execute("SELECT occurrence_count, distinct_video_count FROM taxonomy_proposals")
        assert cur.fetchone() == (3, 3)


def test_case_and_spacing_variants_of_a_proposal_merge(storage: Storage, conn: psycopg.Connection) -> None:
    storage.record_proposal(
        taxonomy_version="v1", axis=TaxonomyAxis.TOPIC, proposed_name="Durable Execution"
    )
    storage.record_proposal(
        taxonomy_version="v1", axis=TaxonomyAxis.TOPIC, proposed_name="  durable   EXECUTION "
    )

    assert _count(conn, "taxonomy_proposals") == 1


def test_normalize_name_folds_case_and_whitespace() -> None:
    assert normalize_name("  Durable   Execution ") == normalize_name("durable execution")


def test_root_level_proposals_do_not_duplicate_on_null_parent(
    storage: Storage, conn: psycopg.Connection
) -> None:
    """A NULL parent must still collide. Plain UNIQUE would let these both in."""
    storage.record_proposal(taxonomy_version="v1", axis=TaxonomyAxis.TOPIC, proposed_name="Agents")
    storage.record_proposal(taxonomy_version="v1", axis=TaxonomyAxis.TOPIC, proposed_name="Agents")

    assert _count(conn, "taxonomy_proposals") == 1


def test_active_taxonomy_ids_excludes_retired_nodes(storage: Storage, conn: psycopg.Connection) -> None:
    """A retired node must not reach the prompt, but must stay citable by old artifacts."""
    _seed_node(conn, "topic_ai")
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO taxonomy_nodes (id, axis, slug, name, taxonomy_version, active)
            VALUES ('topic_old', 'topic', 'topic_old', 'Old', 'v1', false)
            """
        )

    assert storage.active_taxonomy_ids("v1") == {"topic_ai"}


# -- jobs -------------------------------------------------------------------


def test_enqueueing_the_same_work_twice_yields_one_job(storage: Storage, conn: psycopg.Connection) -> None:
    video_id, _ = storage.upsert_video(_video())

    first = storage.enqueue(job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id)
    second = storage.enqueue(job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id)

    assert first is not None
    assert second is None
    assert _count(conn, "jobs") == 1


def test_a_finished_job_does_not_block_re_enqueueing_later(storage: Storage) -> None:
    """The uniqueness is over *active* jobs. A video must be reprocessable next year."""
    video_id, _ = storage.upsert_video(_video())
    first = storage.enqueue(job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id)
    assert first is not None
    storage.complete(first)

    second = storage.enqueue(job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id)
    assert second is not None
    assert second != first


def test_a_claimed_job_is_not_handed_to_a_second_worker(storage: Storage) -> None:
    video_id, _ = storage.upsert_video(_video())
    storage.enqueue(job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id)

    claimed = storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1")
    assert claimed is not None
    assert claimed.attempt == 1

    assert storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-2") is None


def test_two_workers_racing_on_one_job_get_different_rows(migrated_dsn: str) -> None:
    """SKIP LOCKED must let workers pass each other, not hand out the same job twice.

    This is the one test that must commit: two connections cannot see each other's
    uncommitted rows, so a rolled-back fixture could not stage the race at all. It
    therefore cleans up after itself, and uses its own job_type so that a failed
    cleanup surfaces here rather than as a confusing failure in another test.
    """
    job_type = "race_probe"
    video_ids: list[int] = []

    try:
        with psycopg.connect(migrated_dsn) as setup:
            store = Storage(setup)
            for ref in ("race_a", "race_b"):
                video_id, _ = store.upsert_video(_video(ref))
                video_ids.append(video_id)
                store.enqueue(job_type=job_type, subject_type=SUBJECT_VIDEO, subject_id=video_id)
            setup.commit()

        # Neither transaction commits before the other claims, so this is a genuine
        # race rather than two sequential reads.
        with psycopg.connect(migrated_dsn) as one, psycopg.connect(migrated_dsn) as two:
            job_one = Storage(one).claim(job_type=job_type, owner="worker-1")
            job_two = Storage(two).claim(job_type=job_type, owner="worker-2")

            assert job_one is not None
            assert job_two is not None
            assert job_one.id != job_two.id
            one.rollback()
            two.rollback()
    finally:
        # jobs.subject_id is polymorphic, so it carries no foreign key and deleting
        # the videos would leave the jobs behind. Production never deletes a video
        # (FR-002), so this is a test-only concern — but an uncleaned row here would
        # be claimed by another test's worker.
        with psycopg.connect(migrated_dsn) as cleanup:
            with cleanup.cursor() as cur:
                cur.execute("DELETE FROM jobs WHERE job_type = %s", (job_type,))
                cur.execute(
                    "DELETE FROM videos WHERE youtube_video_id = ANY(%s)",
                    (["race_a", "race_b"],),
                )
            cleanup.commit()


def test_an_expired_lease_makes_the_job_claimable_again(storage: Storage, conn: psycopg.Connection) -> None:
    """A worker that crashes must not strand its job forever."""
    from datetime import timedelta

    video_id, _ = storage.upsert_video(_video())
    storage.enqueue(job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id)

    first = storage.claim(job_type=FETCH_TRANSCRIPT, owner="crashed-worker", lease=timedelta(seconds=1))
    assert first is not None

    with conn.cursor() as cur:
        cur.execute(
            "UPDATE jobs SET lease_expires_at = now() - interval '1 minute' WHERE id = %s",
            (first.id,),
        )

    reclaimed = storage.claim(job_type=FETCH_TRANSCRIPT, owner="healthy-worker")
    assert reclaimed is not None
    assert reclaimed.id == first.id
    assert reclaimed.attempt == 2


def test_a_job_stops_being_claimed_once_its_budget_is_spent(storage: Storage) -> None:
    from datetime import timedelta

    video_id, _ = storage.upsert_video(_video())
    storage.enqueue(
        job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id, max_attempts=2
    )

    first = storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1")
    assert first is not None
    assert storage.fail(first.id, error_class=ErrorClass.NETWORK, retry_in=timedelta(seconds=0)) == (
        "pending"
    )

    second = storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1")
    assert second is not None
    assert storage.fail(second.id, error_class=ErrorClass.NETWORK, retry_in=timedelta(seconds=0)) == (
        "failed"
    )

    assert storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1") is None


def test_a_terminal_failure_is_not_retried(storage: Storage) -> None:
    """`not_available` will not become available by asking again."""
    video_id, _ = storage.upsert_video(_video())
    storage.enqueue(job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id)

    job = storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1")
    assert job is not None

    state = storage.fail(job.id, error_class=ErrorClass.NOT_AVAILABLE, retry_in=None)

    assert state == "failed"
    assert storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1") is None


def test_deferring_a_blocked_job_does_not_spend_its_retry_budget(storage: Storage) -> None:
    """The Phase 0B lesson: a provider-wide block is not this job's fault.

    Charging an attempt would burn the budget of work that never ran, which is how
    a run reports failures it never actually attempted.
    """
    from datetime import timedelta

    video_id, _ = storage.upsert_video(_video())
    storage.enqueue(job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id)

    job = storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1")
    assert job is not None
    assert job.attempt == 1

    storage.defer(job.id, retry_in=timedelta(seconds=0), error_class=ErrorClass.RATE_LIMITED)

    row = storage.job_row(job.id)
    assert row is not None
    assert row["state"] == "deferred"
    assert row["attempt"] == 0

    reclaimed = storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1")
    assert reclaimed is not None
    assert reclaimed.attempt == 1


def test_the_circuit_closes_over_jobs_an_earlier_block_already_deferred(storage: Storage) -> None:
    """A second block must push back the jobs the first block left behind.

    `claim` treats a due `deferred` job exactly like a `pending` one, so a queue
    that is already deferred with an expired `retry_at` is fully claimable. If the
    breaker only pushes back `pending` jobs, every cron tick claims one, walks into
    the same wall, and defers one job — forever.
    """
    from datetime import timedelta

    due = timedelta(seconds=0)
    for ref in ("vid_block_1", "vid_block_2", "vid_block_3"):
        video_id, _ = storage.upsert_video(_video(ref))
        storage.enqueue(job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id)

    # A first block leaves the whole queue deferred, and its cooldown then expires.
    first = storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1")
    assert first is not None
    storage.defer(first.id, retry_in=due, error_class=ErrorClass.BLOCKED)
    storage.defer_queue(job_type=FETCH_TRANSCRIPT, retry_in=due, error_class=ErrorClass.BLOCKED)

    # A later run hits the block again. This time nothing is `pending`.
    second = storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1")
    assert second is not None
    storage.defer(second.id, retry_in=timedelta(hours=6), error_class=ErrorClass.BLOCKED)
    moved = storage.defer_queue(
        job_type=FETCH_TRANSCRIPT,
        retry_in=timedelta(hours=6),
        error_class=ErrorClass.BLOCKED,
        exclude_job_id=second.id,
    )

    assert moved == 2, "the breaker ignored the jobs the earlier block had deferred"
    assert storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-2") is None


def test_a_job_that_is_not_due_yet_is_not_claimed(storage: Storage, conn: psycopg.Connection) -> None:
    video_id, _ = storage.upsert_video(_video())
    job_id = storage.enqueue(
        job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id
    )
    with conn.cursor() as cur:
        cur.execute("UPDATE jobs SET retry_at = now() + interval '1 hour' WHERE id = %s", (job_id,))

    assert storage.claim(job_type=FETCH_TRANSCRIPT, owner="worker-1") is None


def test_a_running_job_must_hold_a_lease(storage: Storage, conn: psycopg.Connection) -> None:
    """An owner with no deadline is how a crashed worker holds a job forever."""
    video_id, _ = storage.upsert_video(_video())
    job_id = storage.enqueue(
        job_type=FETCH_TRANSCRIPT, subject_type=SUBJECT_VIDEO, subject_id=video_id
    )

    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute("UPDATE jobs SET state = 'running' WHERE id = %s", (job_id,))


# -- sync -------------------------------------------------------------------


def test_rescanning_a_source_produces_only_changes(storage: Storage, conn: psycopg.Connection) -> None:
    """Re-scan must be cheap AND visible: skipped is reported, not inferred."""
    playlist_ref = "PL_source"
    playlist_id = add_source(storage, ref=playlist_ref, source_type=SourceType.PLAYLIST)

    provider = FakeDiscoveryProvider()
    provider.set_playlist(playlist_ref, [_video("vid_a"), _video("vid_b")])

    first = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)
    assert (first.seen, first.new, first.skipped, first.removed) == (2, 2, 0, 0)

    # A month later: one new video, the old two unchanged.
    provider.set_playlist(playlist_ref, [_video("vid_a"), _video("vid_b"), _video("vid_c")])
    second = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    assert (second.seen, second.new, second.skipped, second.removed) == (3, 1, 2, 0)
    assert _count(conn, "videos") == 3
    assert _count(conn, "jobs") == 3


def test_rescanning_an_unchanged_source_enqueues_nothing(storage: Storage, conn: psycopg.Connection) -> None:
    """No transcript refetch, no LLM call — that is what makes reconcile affordable."""
    playlist_ref = "PL_source"
    playlist_id = add_source(storage, ref=playlist_ref, source_type=SourceType.PLAYLIST)
    provider = FakeDiscoveryProvider()
    provider.set_playlist(playlist_ref, [_video("vid_a")])

    sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)
    jobs_after_first = _count(conn, "jobs")

    report = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    assert report.new == 0
    assert report.skipped == 1
    assert _count(conn, "jobs") == jobs_after_first


def test_a_video_dropped_from_the_source_is_reported_and_kept(storage: Storage, conn: psycopg.Connection) -> None:
    playlist_ref = "PL_source"
    playlist_id = add_source(storage, ref=playlist_ref, source_type=SourceType.PLAYLIST)
    provider = FakeDiscoveryProvider()
    provider.set_playlist(playlist_ref, [_video("vid_a"), _video("vid_b")])
    sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    provider.set_playlist(playlist_ref, [_video("vid_a")])
    report = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    assert report.removed == 1
    assert _count(conn, "videos") == 2


def test_sync_follows_the_cursor_across_pages(storage: Storage, conn: psycopg.Connection) -> None:
    playlist_ref = "PL_source"
    playlist_id = add_source(storage, ref=playlist_ref, source_type=SourceType.PLAYLIST)
    provider = FakeDiscoveryProvider()
    provider.set_pages(
        playlist_ref,
        [
            DiscoveryPage(videos=[_video("vid_a")], cursor="page2"),
            DiscoveryPage(videos=[_video("vid_b")], cursor=None),
        ],
    )

    report = sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    assert report.seen == 2
    assert _count(conn, "videos") == 2
    assert provider.calls == [(playlist_ref, None), (playlist_ref, "page2")]


def test_sync_records_a_run_the_user_can_read(storage: Storage, conn: psycopg.Connection) -> None:
    playlist_ref = "PL_source"
    playlist_id = add_source(storage, ref=playlist_ref, source_type=SourceType.PLAYLIST)
    provider = FakeDiscoveryProvider()
    provider.set_playlist(playlist_ref, [_video("vid_a")])

    sync_source(storage, provider, playlist_id=playlist_id, playlist_ref=playlist_ref)

    with conn.cursor() as cur:
        cur.execute("SELECT seen_count, new_count, skipped_count FROM sync_runs")
        assert cur.fetchone() == (1, 1, 0)
