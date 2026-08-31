"""Postgres storage.

Every write here resolves "is this new?" inside a single statement. There is no
SELECT-then-INSERT anywhere in this file, and adding one would be a bug even if
it passed its tests: the constraint is the truth, the query is a guess.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import psycopg
from psycopg.rows import dict_row

from video_library.models import (
    DiscoveredVideo,
    ErrorClass,
    JobState,
    Segment,
    SourceType,
    SyncReport,
    TaxonomyAxis,
    TranscriptResult,
    TranscriptStatus,
    VideoState,
    check_video_transition,
    normalize_name,
)

DEFAULT_LEASE = timedelta(minutes=15)
ADMIN_JOB_TYPES = frozenset(
    {"sync_source", "fetch_transcript", "fetch_metadata", "enrich_video"}
)


@dataclass(frozen=True, slots=True)
class StoredTranscript:
    id: int
    transcript_hash: str
    language: str
    is_generated: bool
    segments: list[Segment]


@dataclass(frozen=True, slots=True)
class Job:
    id: int
    job_type: str
    subject_type: str
    subject_id: int
    input_hash: str
    attempt: int
    max_attempts: int

    @property
    def attempts_remaining(self) -> int:
        return self.max_attempts - self.attempt


class Storage:
    """Repository over one connection. Callers own the transaction boundary."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    def commit(self) -> None:
        """Commit the caller-owned transaction on this storage connection."""
        self._conn.commit()

    # -- application settings ---------------------------------------------

    def get_settings(self, prefix: str = "") -> dict[str, str]:
        """Return JSON string settings, optionally limited to a key prefix."""
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT key, value FROM app_settings WHERE key LIKE %s ORDER BY key",
                (f"{prefix}%",),
            )
            return {key: value for key, value in cur.fetchall()}

    def set_setting(self, key: str, value: str) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO app_settings (key, value) VALUES (%s, %s::jsonb)
                ON CONFLICT (key) DO UPDATE
                    SET value = EXCLUDED.value, updated_at = now()
                """,
                (key, json.dumps(value)),
            )

    def set_agent_selection(self, *, agent: str, model: str, reasoning_effort: str, timeout: str | None = None) -> None:
        self.set_setting("llm.agent", agent)
        self.set_setting("llm.model", model)
        self.set_setting("llm.reasoning_effort", reasoning_effort)
        if timeout is not None:
            self.set_setting("llm.timeout", timeout)

    # -- worker liveness ----------------------------------------------------

    def upsert_heartbeat(
        self,
        worker_id: str,
        *,
        queue: str | None = None,
        note: str | None = None,
    ) -> None:
        """Create or refresh the single liveness row owned by a worker."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO worker_heartbeats (worker_id, last_seen_at, queue, note)
                VALUES (%s, now(), %s, %s)
                ON CONFLICT (worker_id) DO UPDATE
                    SET last_seen_at = now(),
                        queue = EXCLUDED.queue,
                        note = EXCLUDED.note,
                        updated_at = now()
                """,
                (worker_id, queue, note),
            )

    def read_heartbeats(self) -> list[dict[str, Any]]:
        """Return all worker liveness rows in stable worker-id order."""
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT worker_id, last_seen_at, queue, note, updated_at
                  FROM worker_heartbeats
                 ORDER BY worker_id
                """
            )
            return list(cur.fetchall())

    def delete_stale_heartbeats(self, *, older_than: timedelta) -> int:
        """Remove abandoned worker identities without touching a live heartbeat."""
        with self._conn.cursor() as cur:
            cur.execute(
                "DELETE FROM worker_heartbeats WHERE last_seen_at < now() - %s::interval",
                (older_than,),
            )
            return cur.rowcount

    # -- sources ------------------------------------------------------------

    def upsert_playlist(
        self,
        *,
        youtube_ref: str,
        source_type: SourceType,
        title: str | None = None,
    ) -> int:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO playlists (youtube_ref, source_type, title)
                VALUES (%s, %s, %s)
                ON CONFLICT (youtube_ref) DO UPDATE
                    SET title = COALESCE(EXCLUDED.title, playlists.title),
                        updated_at = now()
                RETURNING id
                """,
                (youtube_ref, source_type.value, title),
            )
            row = cur.fetchone()
            assert row is not None
            return row[0]

    def playlist_ref(self, playlist_id: int) -> str | None:
        with self._conn.cursor() as cur:
            cur.execute("SELECT youtube_ref FROM playlists WHERE id = %s", (playlist_id,))
            row = cur.fetchone()
            return None if row is None else row[0]

    def source_row(self, playlist_id: int) -> dict[str, Any] | None:
        """Return one managed-source row without making network calls."""
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM playlists WHERE id = %s", (playlist_id,))
            return cur.fetchone()

    def try_lock_source_sync(self, playlist_id: int) -> bool:
        """Acquire a transaction-scoped per-source sync lock without waiting.

        The active-job index prevents duplicate queued work; this lock protects
        direct/on-demand callers too. It is deliberately transaction scoped, so
        a crashed worker releases it with its database connection.
        """
        with self._conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_xact_lock(%s)", (playlist_id,))
            row = cur.fetchone()
            assert row is not None
            return bool(row[0])

    def record_source_attempt(self, playlist_id: int) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE playlists
                   SET last_attempt_at = now(), last_error = NULL, updated_at = now()
                 WHERE id = %s
                """,
                (playlist_id,),
            )

    def record_source_success(self, playlist_id: int) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE playlists
                   SET last_success_at = now(), last_error = NULL,
                       last_synced_at = now(), updated_at = now()
                 WHERE id = %s
                """,
                (playlist_id,),
            )

    def record_source_failure(self, playlist_id: int, error_summary: str) -> None:
        """Persist concise source operational state; callers retain full logs elsewhere."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE playlists
                   SET last_attempt_at = now(), last_error = %s, updated_at = now()
                 WHERE id = %s
                """,
                (error_summary[:500], playlist_id),
            )

    def set_source_schedule(self, playlist_id: int, next_scheduled_at: datetime | None) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                "UPDATE playlists SET next_scheduled_at = %s, updated_at = now() WHERE id = %s",
                (next_scheduled_at, playlist_id),
            )

    def claim_due_sources(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """Lock and return due managed sources for one enqueue-only timer pass."""
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT id, source_type::text, youtube_ref, sync_interval_hours
                  FROM playlists
                 WHERE active
                   AND source_type <> 'link_list'
                   AND (next_scheduled_at IS NULL OR next_scheduled_at <= now())
                 ORDER BY next_scheduled_at NULLS FIRST, id
                 FOR UPDATE SKIP LOCKED
                 LIMIT %s
                """,
                (limit,),
            )
            return [dict(row) for row in cur.fetchall()]

    def advance_source_schedule(self, playlist_id: int, *, interval_hours: int) -> None:
        """Move a source's next due time forward after an enqueue attempt."""
        if not 1 <= interval_hours <= 168:
            raise ValueError("sync interval must be between 1 and 168 hours")
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE playlists
                   SET next_scheduled_at = now() + make_interval(hours => %s),
                       updated_at = now()
                 WHERE id = %s
                """,
                (interval_hours, playlist_id),
            )

    # -- append-only ingest history ----------------------------------------

    def create_submission(
        self,
        *,
        raw_input: str,
        input_kind: str,
        status: str,
        canonical_url: str | None = None,
        failure_summary: str | None = None,
        rerun_of_id: int | None = None,
        is_legacy: bool = False,
    ) -> int:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO ingest_submissions (
                    raw_input, input_kind, canonical_url, status, failure_summary,
                    rerun_of_id, is_legacy
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    raw_input,
                    input_kind,
                    canonical_url,
                    status,
                    failure_summary[:500] if failure_summary else None,
                    rerun_of_id,
                    is_legacy,
                ),
            )
            row = cur.fetchone()
            assert row is not None
            return row[0]

    def record_submission_item(
        self,
        *,
        submission_id: int,
        raw_item_ref: str,
        input_kind: str,
        status: str,
        canonical_url: str | None = None,
        video_id: int | None = None,
        playlist_id: int | None = None,
        failure_summary: str | None = None,
    ) -> int:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO ingest_submission_items (
                    submission_id, raw_item_ref, input_kind, canonical_url,
                    video_id, playlist_id, status, failure_summary
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    submission_id,
                    raw_item_ref,
                    input_kind,
                    canonical_url,
                    video_id,
                    playlist_id,
                    status,
                    failure_summary[:500] if failure_summary else None,
                ),
            )
            row = cur.fetchone()
            assert row is not None
            return row[0]

    # -- videos and membership ---------------------------------------------

    def upsert_video(self, video: DiscoveredVideo) -> tuple[int, bool]:
        """Insert or refresh a video. Returns (id, was_created).

        `xmax = 0` is Postgres's own answer to "did this INSERT actually insert?",
        read from the same statement that wrote. Asking in a second query would
        race.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO videos (
                    youtube_video_id, title, channel_id, channel_title,
                    published_at, duration_ms
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (youtube_video_id) DO UPDATE
                    SET title = COALESCE(EXCLUDED.title, videos.title),
                        channel_id = COALESCE(EXCLUDED.channel_id, videos.channel_id),
                        channel_title =
                            COALESCE(EXCLUDED.channel_title, videos.channel_title),
                        published_at = COALESCE(EXCLUDED.published_at, videos.published_at),
                        duration_ms = COALESCE(EXCLUDED.duration_ms, videos.duration_ms),
                        updated_at = now()
                RETURNING id, (xmax = 0) AS created
                """,
                (
                    video.youtube_video_id,
                    video.title,
                    video.channel_id,
                    video.channel_title,
                    video.published_at,
                    video.duration_ms,
                ),
            )
            row = cur.fetchone()
            assert row is not None
            return row[0], row[1]

    def upsert_membership(
        self,
        *,
        playlist_id: int,
        video_id: int,
        position: int | None = None,
    ) -> bool:
        """Record that a video is in a playlist. Returns True if newly linked.

        A membership seen again is refreshed, and one that was `removed` returns
        to `present` — a video can leave a playlist and come back.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO playlist_videos (playlist_id, video_id, position)
                VALUES (%s, %s, %s)
                ON CONFLICT (playlist_id, video_id) DO UPDATE
                    SET position = COALESCE(EXCLUDED.position, playlist_videos.position),
                        state = 'present',
                        last_seen_at = now()
                RETURNING (xmax = 0) AS created
                """,
                (playlist_id, video_id, position),
            )
            row = cur.fetchone()
            assert row is not None
            return row[0]

    def mark_absent_memberships_removed(
        self,
        *,
        playlist_id: int,
        present_video_ids: list[int],
    ) -> int:
        """Mark memberships not seen in this scan as removed. Never deletes (FR-002)."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE playlist_videos
                   SET state = 'removed'
                 WHERE playlist_id = %s
                   AND state = 'present'
                   AND NOT (video_id = ANY(%s))
                """,
                (playlist_id, present_video_ids),
            )
            return cur.rowcount

    def video_identity(self, video_id: int) -> tuple[str, int | None] | None:
        """The YouTube ID plus the known duration, if we have one.

        The duration is what the truncation guard measures against, so it travels
        with the identity rather than being fetched separately and forgotten.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT youtube_video_id, duration_ms FROM videos WHERE id = %s", (video_id,)
            )
            row = cur.fetchone()
            return None if row is None else (row[0], row[1])

    def set_video_duration(self, video_id: int, duration_ms: int) -> None:
        """Record a duration learned from a provider, if we did not have one."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE videos SET duration_ms = %s, updated_at = now()
                 WHERE id = %s AND duration_ms IS NULL
                """,
                (duration_ms, video_id),
            )

    def set_video_metadata(
        self,
        video_id: int,
        *,
        title: str,
        channel_title: str | None,
        channel_id: str | None,
    ) -> None:
        """Record the deterministic publisher layer for a video (taxonomy.md §0)."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE videos
                   SET title = %s,
                       channel_title = %s,
                       channel_id = %s,
                       updated_at = now()
                 WHERE id = %s
                """,
                (title, channel_title, channel_id, video_id),
            )

    def video_ids_missing_channel_title(self) -> list[int]:
        """Return metadata-backfill subjects in stable order."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT id FROM videos WHERE channel_title IS NULL ORDER BY id")
            return [row[0] for row in cur.fetchall()]

    def get_video_state(self, video_id: int) -> VideoState | None:
        with self._conn.cursor() as cur:
            cur.execute("SELECT state FROM videos WHERE id = %s", (video_id,))
            row = cur.fetchone()
            return None if row is None else VideoState(row[0])

    def advance_video_state(self, video_id: int, target: VideoState) -> VideoState:
        """Move a video to `target`, refusing a transition the machine forbids.

        The row is locked for the check, so the current state cannot change between
        validating it and writing the new one.
        """
        with self._conn.cursor() as cur:
            cur.execute("SELECT state FROM videos WHERE id = %s FOR UPDATE", (video_id,))
            row = cur.fetchone()
            if row is None:
                raise LookupError(f"video {video_id} not found")

            current = VideoState(row[0])
            check_video_transition(current, target)

            cur.execute(
                "UPDATE videos SET state = %s, updated_at = now() WHERE id = %s",
                (target.value, video_id),
            )
            return target

    # -- transcripts --------------------------------------------------------

    def save_transcript(
        self,
        *,
        video_id: int,
        result: TranscriptResult,
        coverage_ratio: float | None = None,
    ) -> tuple[int, bool]:
        """Persist a found transcript. Returns (id, was_created).

        Re-fetching an unchanged transcript hits the identity constraint and
        returns the existing row, which is what stops the LLM from running twice.
        """
        if result.status is not TranscriptStatus.FOUND:
            raise ValueError(f"cannot save a {result.status} transcript")

        digest = result.transcript_hash
        assert digest is not None
        segments = [segment.as_dict() for segment in result.segments]

        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO transcripts (
                    video_id, provider, provider_version, language, is_generated,
                    segments, transcript_hash, character_count, segment_count,
                    coverage_ratio, provider_metadata
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (video_id, provider, language, transcript_hash) DO UPDATE
                    SET retrieved_at = now()
                RETURNING id, (xmax = 0) AS created
                """,
                (
                    video_id,
                    result.provider,
                    result.provider_version,
                    result.language,
                    result.is_generated,
                    json.dumps(segments),
                    digest,
                    result.character_count,
                    len(result.segments),
                    coverage_ratio,
                    json.dumps(result.provider_metadata),
                ),
            )
            row = cur.fetchone()
            assert row is not None
            return row[0], row[1]

    def video_title(self, video_id: int) -> str | None:
        with self._conn.cursor() as cur:
            cur.execute("SELECT title FROM videos WHERE id = %s", (video_id,))
            row = cur.fetchone()
            return None if row is None else row[0]

    def latest_transcript(self, video_id: int) -> StoredTranscript | None:
        """The most recently retrieved transcript for a video.

        Ordered by retrieval rather than by provider preference: if a manual
        import or a later fetch replaced an auto caption, that is the one the
        summary should read.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, transcript_hash, language, is_generated, segments
                  FROM transcripts
                 WHERE video_id = %s
                 ORDER BY retrieved_at DESC, id DESC
                 LIMIT 1
                """,
                (video_id,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            return StoredTranscript(
                id=row[0],
                transcript_hash=row[1],
                language=row[2],
                is_generated=row[3],
                segments=[Segment.from_dict(item) for item in row[4]],
            )

    def get_transcript_segments(self, transcript_id: int) -> list[Segment]:
        with self._conn.cursor() as cur:
            cur.execute("SELECT segments FROM transcripts WHERE id = %s", (transcript_id,))
            row = cur.fetchone()
            if row is None:
                raise LookupError(f"transcript {transcript_id} not found")
            return [Segment.from_dict(item) for item in row[0]]

    # -- artifacts ----------------------------------------------------------

    def save_artifact(
        self,
        *,
        video_id: int,
        artifact_type: str,
        input_hash: str,
        model: str,
        provider: str,
        prompt_version: str,
        schema_version: str,
        taxonomy_version: str,
        output: dict[str, Any],
        model_options: dict[str, Any] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> tuple[int, bool]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO artifacts (
                    video_id, artifact_type, input_hash, model, provider,
                    prompt_version, schema_version, taxonomy_version, output,
                    model_options, input_tokens, output_tokens
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (video_id, artifact_type, input_hash, prompt_version,
                             taxonomy_version)
                    DO NOTHING
                RETURNING id
                """,
                (
                    video_id,
                    artifact_type,
                    input_hash,
                    model,
                    provider,
                    prompt_version,
                    schema_version,
                    taxonomy_version,
                    json.dumps(output),
                    json.dumps(model_options or {}),
                    input_tokens,
                    output_tokens,
                ),
            )
            row = cur.fetchone()
            if row is not None:
                return row[0], True

            # DO NOTHING returns nothing, so the row already existed. Read it back;
            # the caller needs the ID and must not be told it created one.
            cur.execute(
                """
                SELECT id FROM artifacts
                 WHERE video_id = %s AND artifact_type = %s AND input_hash = %s
                   AND prompt_version = %s AND taxonomy_version = %s
                """,
                (video_id, artifact_type, input_hash, prompt_version, taxonomy_version),
            )
            existing = cur.fetchone()
            assert existing is not None
            return existing[0], False

    def find_artifact(
        self,
        *,
        video_id: int,
        artifact_type: str,
        input_hash: str,
        prompt_version: str,
        taxonomy_version: str,
    ) -> dict[str, Any] | None:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT * FROM artifacts
                 WHERE video_id = %s AND artifact_type = %s AND input_hash = %s
                   AND prompt_version = %s AND taxonomy_version = %s
                """,
                (video_id, artifact_type, input_hash, prompt_version, taxonomy_version),
            )
            return cur.fetchone()

    # -- taxonomy -----------------------------------------------------------

    def active_taxonomy_ids(self, taxonomy_version: str) -> set[str]:
        """The allowlist handed to the LLM. Only these IDs may come back."""
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM taxonomy_nodes WHERE taxonomy_version = %s AND active",
                (taxonomy_version,),
            )
            return {row[0] for row in cur.fetchall()}

    def link_taxonomy(
        self,
        *,
        video_id: int,
        artifact_id: int,
        taxonomy_node_id: str,
        confidence: float | None = None,
        evidence: list[dict[str, Any]] | None = None,
    ) -> bool:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO video_taxonomy (
                    video_id, artifact_id, taxonomy_node_id, confidence, evidence
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (artifact_id, taxonomy_node_id) DO NOTHING
                RETURNING id
                """,
                (
                    video_id,
                    artifact_id,
                    taxonomy_node_id,
                    confidence,
                    json.dumps(evidence or []),
                ),
            )
            return cur.fetchone() is not None

    def record_proposal(
        self,
        *,
        taxonomy_version: str,
        axis: TaxonomyAxis,
        proposed_name: str,
        parent_id: str | None = None,
        scope_note: str | None = None,
        evidence: list[dict[str, Any]] | None = None,
    ) -> tuple[int, bool]:
        """Queue a proposal, merging with an identical one. Returns (id, was_created).

        The same idea arriving from a second video bumps the counts rather than
        creating a rival row — that is what makes batch review possible.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO taxonomy_proposals (
                    taxonomy_version, axis, parent_id, proposed_name,
                    normalized_name, scope_note, evidence
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (taxonomy_version, axis, parent_id, normalized_name) DO UPDATE
                    SET occurrence_count = taxonomy_proposals.occurrence_count + 1,
                        distinct_video_count = taxonomy_proposals.distinct_video_count + 1,
                        evidence = taxonomy_proposals.evidence || EXCLUDED.evidence,
                        updated_at = now()
                RETURNING id, (xmax = 0) AS created
                """,
                (
                    taxonomy_version,
                    axis.value,
                    parent_id,
                    proposed_name,
                    normalize_name(proposed_name),
                    scope_note,
                    json.dumps(evidence or []),
                ),
            )
            row = cur.fetchone()
            assert row is not None
            return row[0], row[1]

    # -- jobs ---------------------------------------------------------------

    def enqueue(
        self,
        *,
        job_type: str,
        subject_type: str,
        subject_id: int,
        input_hash: str = "",
        max_attempts: int = 5,
    ) -> int | None:
        """Queue work. Returns the job id, or None if an active job already exists.

        The partial unique index decides, not a lookup: two workers racing to
        enqueue the same subject produce one job.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO jobs (job_type, subject_type, subject_id, input_hash,
                                  max_attempts)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (job_type, subject_type, subject_id, input_hash)
                    WHERE state IN ('pending', 'running', 'deferred')
                    DO NOTHING
                RETURNING id
                """,
                (job_type, subject_type, subject_id, input_hash, max_attempts),
            )
            row = cur.fetchone()
            return None if row is None else row[0]

    def claim(
        self,
        *,
        job_type: str,
        owner: str,
        lease: timedelta = DEFAULT_LEASE,
        now: datetime | None = None,
    ) -> Job | None:
        """Claim one due job under a lease, or return None.

        `FOR UPDATE SKIP LOCKED` lets several workers claim concurrently without
        handing the same job to two of them. A `running` job whose lease expired is
        claimable again — that is the whole point of a lease, and it is why a
        crashed worker does not strand its work.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE jobs
                   SET state = 'running',
                       attempt = attempt + 1,
                       lease_owner = %(owner)s,
                       lease_expires_at = COALESCE(%(now)s, now()) + %(lease)s,
                       updated_at = now()
                 WHERE id = (
                     SELECT id FROM jobs
                      WHERE job_type = %(job_type)s
                        AND attempt < max_attempts
                        AND (
                            (state IN ('pending', 'deferred')
                             AND retry_at <= COALESCE(%(now)s, now()))
                            OR (state = 'running'
                                AND lease_expires_at < COALESCE(%(now)s, now()))
                        )
                      ORDER BY retry_at, id
                      FOR UPDATE SKIP LOCKED
                      LIMIT 1
                 )
                RETURNING id, job_type, subject_type, subject_id, input_hash,
                          attempt, max_attempts
                """,
                {"owner": owner, "lease": lease, "job_type": job_type, "now": now},
            )
            row = cur.fetchone()
            if row is None:
                return None
            return Job(
                id=row[0],
                job_type=row[1],
                subject_type=row[2],
                subject_id=row[3],
                input_hash=row[4],
                attempt=row[5],
                max_attempts=row[6],
            )

    def complete(self, job_id: int) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE jobs
                   SET state = 'succeeded', lease_owner = NULL, lease_expires_at = NULL,
                       error_class = NULL, error_summary = NULL, updated_at = now()
                 WHERE id = %s
                """,
                (job_id,),
            )

    def fail(
        self,
        job_id: int,
        *,
        error_class: ErrorClass,
        error_summary: str | None = None,
        retry_in: timedelta | None = None,
    ) -> JobState:
        """Record a failure. Retries while the budget allows, then gives up.

        Returns the resulting state so the caller does not have to re-read it.
        """
        retryable = retry_in is not None
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE jobs
                   SET state = CASE
                           WHEN %(retryable)s AND attempt < max_attempts THEN 'pending'
                           ELSE 'failed'
                       END::job_state,
                       retry_at = CASE
                           WHEN %(retryable)s THEN now() + %(retry_in)s
                           ELSE retry_at
                       END,
                       lease_owner = NULL,
                       lease_expires_at = NULL,
                       error_class = %(error_class)s,
                       error_summary = %(error_summary)s,
                       updated_at = now()
                 WHERE id = %(job_id)s
                RETURNING state
                """,
                {
                    "retryable": retryable,
                    "retry_in": retry_in or timedelta(0),
                    "error_class": error_class.value,
                    "error_summary": error_summary,
                    "job_id": job_id,
                },
            )
            row = cur.fetchone()
            assert row is not None
            return JobState(row[0])

    def defer(
        self,
        job_id: int,
        *,
        retry_in: timedelta,
        error_class: ErrorClass,
        error_summary: str | None = None,
        observed_rate_limit: bool = False,
    ) -> None:
        """Park a job without spending an attempt.

        A provider-wide block is not this job's fault. Charging it an attempt would
        burn the retry budget of work that never actually ran (the Phase 0B lesson).

        `observed_rate_limit` says "this job really did hit a 429", and is the
        only thing that stamps `rate_limited_at` — the column the escalation
        counter reads. It is an explicit argument rather than something inferred
        from `error_class` or from `error_summary` being non-NULL, because the
        breaker also defers jobs it merely *parked*, and those two must never be
        confused. Inferring it would force the caller to suppress the diagnostic
        in order to stay out of the counter, which is how the reason for opening
        the circuit went missing in the first place.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE jobs
                   SET state = 'deferred',
                       attempt = GREATEST(attempt - 1, 0),
                       retry_at = now() + %s,
                       lease_owner = NULL,
                       lease_expires_at = NULL,
                       error_class = %s,
                       error_summary = %s,
                       -- Stamped only when the caller says this job actually
                       -- observed a rate limit. The breaker's own defers —
                       -- collateral `defer_queue`, and the escalating job it
                       -- parks — must never write it, or the circuit would
                       -- refresh the clock on the evidence it later reads.
                       -- An earlier stamp survives a defer for a different
                       -- reason; the escalation window bounds it.
                       rate_limited_at = CASE
                           WHEN %s THEN now()
                           ELSE rate_limited_at
                       END,
                       updated_at = now()
                 WHERE id = %s
                """,
                (
                    retry_in,
                    error_class.value,
                    error_summary,
                    observed_rate_limit,
                    job_id,
                ),
            )

    def recent_rate_limit_count(
        self, window: timedelta, *, job_type: str, exclude_job_id: int | None = None
    ) -> int:
        """How many single-job `RATE_LIMITED` defers happened on one queue
        in the last `window`.

        The escalation counter lives in `jobs` rather than in a `run_*_worker`
        call: a daemon tick claims one job and returns, so any in-memory state
        dies between ticks. The signal has to survive a process boundary, and
        it has to be observable from a row query (so the next incident can
        read it without re-running anything).

        The invariant: **opening the circuit must not change the count that
        decides whether to open the circuit** — neither by adding rows nor by
        refreshing the clock on rows already there.

        That rules out both of the obvious columns:

        - `state = 'deferred' AND error_class = 'rate_limited'` is the stamp
          the breaker's own collateral `defer_queue` writes. It is *not*
          evidence of a 429; it is the breaker's own output.
        - `updated_at` means "when was this row last touched", not "when did
          this job observe a 429" — and `defer_queue` touches every claimable
          row. Counting on it resurrected expired evidence: measured
          2026-07-20, a 40-minute-old rate limit reappeared inside a
          15-minute window as soon as the circuit opened once.

        So the count reads `rate_limited_at`, written only by the per-job
        `defer` path (migration 0009) and never by `defer_queue`. It records
        the event, so it ages out on schedule no matter what the breaker does
        afterwards.

        `job_type` scopes the count to one queue — the three queues share an
        origin IP but are different network surfaces, and a 429 on one does
        not push another over its threshold.

        `exclude_job_id` leaves out the job the caller is deciding about. The
        caller reads this count and then adds one for the 429 in hand; without
        the exclusion, a job that was rate limited earlier in the window and is
        now being retried would be counted twice — once from its own stale
        stamp and once as the current outcome.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(*)
                  FROM jobs
                 WHERE job_type = %s
                   AND rate_limited_at >= now() - %s::interval
                   AND (%s::bigint IS NULL OR id <> %s)
                """,
                (job_type, window, exclude_job_id, exclude_job_id),
            )
            row = cur.fetchone()
            assert row is not None
            return int(row[0])

    def defer_queue(
        self,
        *,
        job_type: str,
        retry_in: timedelta,
        error_class: ErrorClass,
        exclude_job_id: int | None = None,
    ) -> int:
        """Push back every other claimable job of this type. Returns how many moved.

        When a provider blocks, the block is not specific to the job that found
        it. Deferring only that one job leaves the rest claimable, so the next
        caller — a cron tick minutes later — walks straight back into the wall
        and deepens the block. The circuit has to close over the whole queue.

        "Claimable" must mean exactly what `claim` means by it, which includes a
        `deferred` job whose `retry_at` has come due. Matching only `pending`
        misses the jobs an earlier block already deferred — the whole queue, in
        the case that matters most — so the breaker would reopen one job per
        tick forever. `GREATEST` keeps this from ever pulling a job forward.

        `exclude_job_id` leaves out the job the caller has already deferred, so
        the two counts sum to the number of jobs actually parked rather than
        reporting that one of them twice.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE jobs
                   SET state = 'deferred',
                       retry_at = GREATEST(retry_at, now() + %s),
                       error_class = %s,
                       updated_at = now()
                 WHERE job_type = %s
                   AND state IN ('pending', 'deferred')
                   AND (%s::bigint IS NULL OR id <> %s)
                """,
                (retry_in, error_class.value, job_type, exclude_job_id, exclude_job_id),
            )
            return cur.rowcount

    def mark_queue_due(self, job_type: str) -> int:
        """Re-open retryable terminal work for one known queue.

        Terminal history can contain several failed rows for one work identity,
        and an older failed row may coexist with a newer active job. At most the
        newest retry candidate per identity is re-opened; work that is already
        active and older terminal history are left alone so the active-job
        identity constraint remains true.
        """
        if job_type not in ADMIN_JOB_TYPES:
            known = ", ".join(sorted(ADMIN_JOB_TYPES))
            raise ValueError(f"job_type must be one of: {known}")

        with self._conn.cursor() as cur:
            cur.execute(
                """
                WITH candidates AS (
                    SELECT DISTINCT ON (
                               target.job_type, target.subject_type,
                               target.subject_id, target.input_hash
                           ) target.id
                      FROM jobs target
                     WHERE target.job_type = %s
                       AND target.state IN ('deferred', 'failed')
                       AND NOT EXISTS (
                           SELECT 1
                             FROM jobs active
                            WHERE active.id <> target.id
                              AND active.job_type = target.job_type
                              AND active.subject_type = target.subject_type
                              AND active.subject_id = target.subject_id
                              AND active.input_hash = target.input_hash
                              AND active.state IN ('pending', 'running', 'deferred')
                       )
                     ORDER BY target.job_type, target.subject_type,
                              target.subject_id, target.input_hash,
                              target.updated_at DESC, target.id DESC
                )
                UPDATE jobs target
                   SET state = 'pending',
                       retry_at = now(),
                       lease_owner = NULL,
                       lease_expires_at = NULL,
                       updated_at = now()
                  FROM candidates
                 WHERE target.id = candidates.id
                """,
                (job_type,),
            )
            return cur.rowcount

    def job_row(self, job_id: int) -> dict[str, Any] | None:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM jobs WHERE id = %s", (job_id,))
            return cur.fetchone()

    # -- sync visibility ----------------------------------------------------

    def record_sync_run(
        self,
        *,
        playlist_id: int,
        report: SyncReport,
        cursor: str | None = None,
        error_class: ErrorClass | None = None,
        error_summary: str | None = None,
    ) -> int:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO sync_runs (
                    playlist_id, finished_at, seen_count, new_count, already_present_count,
                    removed_count, cursor, error_class, error_summary
                )
                VALUES (%s, now(), %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    playlist_id,
                    report.seen,
                    report.new,
                    report.already_present,
                    report.removed,
                    cursor,
                    error_class.value if error_class else None,
                    error_summary,
                ),
            )
            row = cur.fetchone()
            assert row is not None
            return row[0]
