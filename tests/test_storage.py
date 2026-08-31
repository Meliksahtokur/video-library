"""Storage helpers that the worker reads to make decisions.

The escalation counter used to live in memory inside `run_transcript_worker`.
That state died with the function — a daemon tick claims one job, returns,
and the next tick starts at zero. The fix is to derive the count from the
`jobs` table on entry, so the signal survives a restart and is observable
from a row query.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from video_library.models import DiscoveredVideo, ErrorClass, SourceType
from video_library.services import add_source, ingest_video
from video_library.storage import Storage

pytestmark = pytest.mark.postgres

LANGUAGES = ["en"]


class _Recorder:
    def __init__(self) -> None:
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def jitter(self, low: float, high: float) -> float:
        return (low + high) / 2


def _seed_video(storage: Storage, youtube_id: str) -> int:
    """Insert one video, returning its id.

    The other test files assert `created=True` because they run in their
    own playlist. This file shares `PL_storage` across two tests in the
    same session, so a second insert of the same youtube id is correctly
    an upsert with `created=False`. The job rows are what the count
    test cares about, and the test's `ingest_video` call is what produces
    them, so the upsert outcome is irrelevant.
    """
    playlist = add_source(storage, ref="PL_storage", source_type=SourceType.PLAYLIST)
    video_id, _ = ingest_video(
        storage, DiscoveredVideo(youtube_video_id=youtube_id), playlist_id=playlist
    )
    return video_id


def test_recent_rate_limit_count_returns_zero_for_an_empty_queue(storage: Storage) -> None:
    assert storage.recent_rate_limit_count(timedelta(minutes=15), job_type="fetch_transcript") == 0


def test_recent_rate_limit_count_excludes_bulk_collateral_defers(
    storage: Storage,
) -> None:
    """The counter must not count rows the breaker itself wrote.

    This is the regression test for the 2026-07-20 follow-up defect:
    `defer_queue` set its own `state='deferred', error_class='rate_limited',
    updated_at=now()` stamp, so the counter read the breaker's own blast
    radius and pinned the count at 8 for the full window. The fix is a
    dedicated `rate_limited_at` column that only an explicitly-flagged
    per-job defer writes; `defer_queue` never touches it. The invariant:
    opening the circuit must not change the count that decides whether to
    open the circuit — neither by adding rows nor by refreshing the clock
    on rows already there.
    """
    # 8 jobs, all deferred via the bulk path with a rate_limited class
    # and no error_summary. This is what `defer_queue` produces during
    # the BLOCKED / RATE_LIMITED escalation paths.
    job_ids: list[int] = []
    for index in range(8):
        _seed_video(storage, f"vid_{index}")
        with storage._conn.cursor() as cur:  # noqa: SLF001
            cur.execute(
                "SELECT id FROM jobs WHERE job_type = 'fetch_transcript' "
                "AND subject_id = (SELECT id FROM videos WHERE youtube_video_id = %s)",
                (f"vid_{index}",),
            )
            (job_id,) = cur.fetchone()  # type: ignore[misc]
        job_ids.append(job_id)
    moved = storage.defer_queue(
        job_type="fetch_transcript",
        retry_in=timedelta(hours=6),
        error_class=ErrorClass.RATE_LIMITED,
    )
    assert moved == 8

    # The bulk defer wrote 8 rows that LOOK like rate_limited evidence.
    # The counter must not see them — they are the breaker's own output.
    assert (
        storage.recent_rate_limit_count(
            timedelta(minutes=15), job_type="fetch_transcript"
        )
        == 0
    )


def test_recent_rate_limit_count_counts_evidence_bearing_defers(
    storage: Storage,
) -> None:
    """The counter does see defers the caller marked as real 429 observations.

    Companion to `test_recent_rate_limit_count_excludes_bulk_collateral_defers`:
    what separates "a job hit a 429" from "the breaker parked this job" is the
    explicit `observed_rate_limit` flag, not the presence of a summary. Both
    kinds of row carry a diagnostic — only one is evidence.
    """
    job_ids: list[int] = []
    for index in range(3):
        _seed_video(storage, f"vid_{index}")
        with storage._conn.cursor() as cur:  # noqa: SLF001
            cur.execute(
                "SELECT id FROM jobs WHERE job_type = 'fetch_transcript' "
                "AND subject_id = (SELECT id FROM videos WHERE youtube_video_id = %s)",
                (f"vid_{index}",),
            )
            (job_id,) = cur.fetchone()  # type: ignore[misc]
        job_ids.append(job_id)
        storage.defer(
            job_id,
            retry_in=timedelta(minutes=5),
            error_class=ErrorClass.RATE_LIMITED,
            error_summary="rate_limited:429",
            observed_rate_limit=True,
        )
    # Plus one bulk row that should NOT be counted.
    storage.defer_queue(
        job_type="fetch_transcript",
        retry_in=timedelta(hours=6),
        error_class=ErrorClass.RATE_LIMITED,
        exclude_job_id=job_ids[-1],
    )

    assert (
        storage.recent_rate_limit_count(
            timedelta(minutes=15), job_type="fetch_transcript"
        )
        == 3
    )


def test_recent_rate_limit_count_scopes_to_one_queue(storage: Storage) -> None:
    """A 429 on one `job_type` must not push another over its threshold.

    The three queues share an origin IP but are different network
    surfaces. The counter is per-queue: 3 transcript 429s do not raise
    the metadata count.
    """
    # Transcript: 3 evidence-bearing rate_limited defers.
    for index in range(3):
        _seed_video(storage, f"t_{index}")
        with storage._conn.cursor() as cur:  # noqa: SLF001
            cur.execute(
                "SELECT id FROM jobs WHERE job_type = 'fetch_transcript' "
                "AND subject_id = (SELECT id FROM videos WHERE youtube_video_id = %s)",
                (f"t_{index}",),
            )
            (job_id,) = cur.fetchone()  # type: ignore[misc]
        storage.defer(
            job_id,
            retry_in=timedelta(minutes=5),
            error_class=ErrorClass.RATE_LIMITED,
            error_summary="rate_limited:429",
            observed_rate_limit=True,
        )
    # Metadata: 0 rate_limited defers.
    assert (
        storage.recent_rate_limit_count(
            timedelta(minutes=15), job_type="fetch_metadata"
        )
        == 0
    )
    # Transcript: 3 — its own queue.
    assert (
        storage.recent_rate_limit_count(
            timedelta(minutes=15), job_type="fetch_transcript"
        )
        == 3
    )


def test_recent_rate_limit_count_counts_only_recent_rate_limited_rows(
    storage: Storage,
) -> None:
    """Window-bounded: old rows do not count, non-rate-limited rows do not count.

    `_seed_video` enqueues one `fetch_transcript` job per video, which gives
    Five videos, three classified RATE_LIMITED, one BLOCKED, one NETWORK.
    The helper returns 3.
    """

    classifications = [
        ErrorClass.RATE_LIMITED,
        ErrorClass.RATE_LIMITED,
        ErrorClass.RATE_LIMITED,
        ErrorClass.BLOCKED,
        ErrorClass.NETWORK,
    ]
    job_ids: list[int] = []
    for index, error_class in enumerate(classifications):
        _seed_video(storage, f"vid_{index}")
        # `_seed_video` enqueues one `fetch_transcript` job per video via
        # `ingest_video`. Read it back rather than re-enqueueing (which
        # would hit the unique-active-job constraint and return None).
        with storage._conn.cursor() as cur:  # noqa: SLF001
            cur.execute(
                "SELECT id FROM jobs WHERE job_type = 'fetch_transcript' "
                "AND subject_id = (SELECT id FROM videos WHERE youtube_video_id = %s) "
                "ORDER BY id",
                (f"vid_{index}",),
            )
            (job_id,) = cur.fetchone()  # type: ignore[misc]
        job_ids.append(job_id)

        retry_in = (
            timedelta(minutes=5)
            if error_class is ErrorClass.RATE_LIMITED
            else timedelta(hours=6 if error_class is ErrorClass.BLOCKED else 10)
        )
        summary = (
            "rate_limited:429"
            if error_class is ErrorClass.RATE_LIMITED
            else f"{error_class.value}:sample"
        )
        storage.defer(
            job_id,
            retry_in=retry_in,
            error_class=error_class,
            error_summary=summary,
            observed_rate_limit=error_class is ErrorClass.RATE_LIMITED,
        )

    assert storage.recent_rate_limit_count(
        timedelta(minutes=15), job_type="fetch_transcript"
    ) == 3


def _transcript_job_id(storage: Storage, youtube_id: str) -> int:
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT id FROM jobs WHERE job_type = 'fetch_transcript' "
            "AND subject_id = (SELECT id FROM videos WHERE youtube_video_id = %s)",
            (youtube_id,),
        )
        (job_id,) = cur.fetchone()  # type: ignore[misc]
    return int(job_id)


def test_opening_the_circuit_does_not_revive_expired_evidence(
    storage: Storage,
) -> None:
    """A 429 that has aged out must not come back when the breaker fires.

    Regression test for the second self-amplification defect, measured
    2026-07-20: the counter read `updated_at`, and the breaker's collateral
    `defer_queue` bumps `updated_at` on every claimable row without clearing
    the evidence. So a 40-minute-old rate limit reappeared inside a 15-minute
    window as soon as the circuit opened once — and since a circuit opening
    touches the whole queue, several expired 429s revived together and pinned
    the count at the threshold.

    `rate_limited_at` records the event instead of the row's last touch, so it
    ages out on schedule no matter what the breaker does afterwards.
    """
    window = timedelta(minutes=15)
    for index in range(4):
        _seed_video(storage, f"vid_revive_{index}")
    aged = [_transcript_job_id(storage, f"vid_revive_{index}") for index in range(2)]

    for job_id in aged:
        storage.defer(
            job_id,
            retry_in=timedelta(minutes=5),
            error_class=ErrorClass.RATE_LIMITED,
            error_summary="rate_limited:429",
            observed_rate_limit=True,
        )
    assert storage.recent_rate_limit_count(window, job_type="fetch_transcript") == 2

    # Age the evidence past the window. It must stop counting.
    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute(
            "UPDATE jobs SET rate_limited_at = now() - interval '40 minutes' "
            "WHERE id = ANY(%s)",
            (aged,),
        )
    assert storage.recent_rate_limit_count(window, job_type="fetch_transcript") == 0

    # The breaker fires and re-stamps every claimable row. The expired
    # evidence must stay expired — this returned 1 before the fix.
    storage.defer_queue(
        job_type="fetch_transcript",
        retry_in=timedelta(hours=6),
        error_class=ErrorClass.RATE_LIMITED,
    )
    assert storage.recent_rate_limit_count(window, job_type="fetch_transcript") == 0


def test_a_defer_can_record_its_reason_without_feeding_the_counter(
    storage: Storage,
) -> None:
    """The diagnostic and the counter are independent columns.

    An earlier design inferred "this was a real 429" from `error_summary`
    being non-NULL, which forced the breaker to blank the summary of the very
    job that tripped it in order to stay out of its own counter — deleting the
    one row an operator reads first. `observed_rate_limit` carries that signal
    now, so a row can hold its reason and still not count as evidence.
    """
    _seed_video(storage, "vid_diag")
    job_id = _transcript_job_id(storage, "vid_diag")

    storage.defer(
        job_id,
        retry_in=timedelta(hours=6),
        error_class=ErrorClass.RATE_LIMITED,
        error_summary="yt_dlp: rate_limited:429",
        observed_rate_limit=False,
    )

    with storage._conn.cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT error_summary FROM jobs WHERE id = %s", (job_id,))
        (summary,) = cur.fetchone()  # type: ignore[misc]

    assert summary == "yt_dlp: rate_limited:429"
    assert storage.recent_rate_limit_count(
        timedelta(minutes=15), job_type="fetch_transcript"
    ) == 0
