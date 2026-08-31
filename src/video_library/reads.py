"""Read-only queries for the library viewer.

This module is the operation boundary shared by HTML and JSON callers. It owns
all schema, filtering, and pagination knowledge; the web facade only maps HTTP
inputs to these functions and serializes their plain-data results.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import timedelta
from typing import Any

import psycopg
from psycopg.rows import dict_row

from video_library.adapters.registry import AGENT_SPECS, DEFAULT_AGENT, discover_agents
from video_library.models import JobState
from video_library.storage import ADMIN_JOB_TYPES, Storage

_LLM_TIMEOUT_DEFAULT = 300

# Content facets live in the LLM artifact; publisher is the deterministic layer on
# the videos row (taxonomy.md §0). Both are filterable, so both are FACETS, but they
# read from different places.
CONTENT_FACETS = ("topic", "level", "purpose", "content_type", "language")
FACETS = (*CONTENT_FACETS, "publisher")
DEFAULT_LIMIT = 50
MAX_LIMIT = 200
HEARTBEAT_STALE_AFTER = timedelta(seconds=90)
METRICS_WINDOW = timedelta(minutes=60)
METRICS_BUCKET_MINUTES = 5

QUEUE_ORDER = ("sync_source", "fetch_transcript", "fetch_metadata", "enrich_video")
JOB_STATES = tuple(state.value for state in JobState)

_LATEST_SUMMARIES = """
    SELECT DISTINCT ON (video_id)
           id, video_id, output, model, provider, model_options,
           prompt_version, schema_version, taxonomy_version, created_at
      FROM artifacts
     WHERE artifact_type = 'summary'
     ORDER BY video_id, created_at DESC, id DESC
"""


def agent_settings(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """Read saved and daemon-reported LLM selections without writing in web reads."""
    settings = Storage(conn).get_settings("llm.")
    discovered = discover_agents()
    selected_agent = settings.get("llm.agent", DEFAULT_AGENT)
    # When nothing is discovered, the panel renders the existing
    # "no agent CLI" affordance and the model/effort selects are not
    # shown at all. We still have to return *some* model_options shape
    # for the active-echo comparison, so fall back to the Codex spec from
    # the import-time catalogue (a static description, not a runtime
    # decision). The selected spec must come from the *currently
    # discovered* mapping when there is one, so a Hermes selection
    # whose binary or catalogue has disappeared still resolves the
    # same way the resolver does.
    if discovered:
        selected_spec = (
            discovered.get(selected_agent)
            or discovered.get(DEFAULT_AGENT)
            or next(iter(discovered.values()))
        )
    else:
        selected_spec = AGENT_SPECS[DEFAULT_AGENT]
    selected = {
        "agent": selected_agent,
        "model": settings.get("llm.model", selected_spec.default_model),
        "reasoning_effort": settings.get(
            "llm.reasoning_effort", selected_spec.default_reasoning_effort
        ),
        "timeout": settings.get("llm.timeout", str(_LLM_TIMEOUT_DEFAULT)),
    }
    active_keys = ("llm.active.agent", "llm.active.model", "llm.active.reasoning_effort")
    active = (
        {
            "agent": settings[active_keys[0]],
            "model": settings[active_keys[1]],
            "reasoning_effort": settings[active_keys[2]],
            "timeout": settings.get("llm.active.timeout", settings.get("llm.timeout", str(_LLM_TIMEOUT_DEFAULT))),
        }
        if all(key in settings for key in active_keys)
        else None
    )
    # Built from the *discovered* mapping, not the static AGENT_SPECS: agents
    # whose catalogue is resolved at discovery time (Hermes) never appear in
    # the import-time dict, and the browser needs their models to repopulate
    # the model/effort selects when the agent dropdown changes.
    catalog = {
        name: {
            "models": list(spec.models),
            "reasoning_efforts": list(spec.reasoning_efforts),
            "default_model": spec.default_model,
            "default_reasoning_effort": spec.default_reasoning_effort,
        }
        for name, spec in discovered.items()
    }
    return {
        "discovered": [
            {"name": spec.name, "models": list(spec.models), "reasoning_efforts": list(spec.reasoning_efforts),
             "default_model": spec.default_model, "default_reasoning_effort": spec.default_reasoning_effort}
            for spec in discovered.values()
        ],
        "selected": selected,
        "selected_spec": {
            "models": list(selected_spec.models),
            "reasoning_efforts": list(selected_spec.reasoning_efforts),
            "default_model": selected_spec.default_model,
            "default_reasoning_effort": selected_spec.default_reasoning_effort,
        },
        "active": active,
        "pending_restart": selected != active,
        "any_discovered": bool(discovered),
        "agent_catalog_json": json.dumps(catalog),
    }


def library_stats(conn: psycopg.Connection[Any]) -> dict[str, int]:
    """Return the counts displayed in the library header."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
              (SELECT count(*) FROM videos),
              (SELECT count(*) FROM transcripts),
              (SELECT count(DISTINCT video_id)
                 FROM artifacts WHERE artifact_type = 'summary'),
              (SELECT count(*) FROM jobs WHERE state IN ('pending', 'deferred'))
            """
        )
        row = cur.fetchone()
    assert row is not None
    return {
        "videos": row[0],
        "transcripts": row[1],
        "summaries": row[2],
        "pending_jobs": row[3],
    }


def queue_status(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """Return queue detail, circuit state, and worker liveness for the panel."""
    counts: dict[str, dict[str, int]] = {
        queue: {state: 0 for state in JOB_STATES} for queue in QUEUE_ORDER
    }
    soonest_retry: dict[str, Any] = {queue: None for queue in QUEUE_ORDER}
    blocked: dict[str, bool] = {queue: False for queue in QUEUE_ORDER}
    block_reason: dict[str, str | None] = {queue: None for queue in QUEUE_ORDER}

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT job_type, state::text, count(*),
                   min(retry_at) FILTER (WHERE state = 'deferred'),
                   bool_or(
                       state IN ('deferred', 'failed')
                       AND error_class IN ('blocked', 'rate_limited')
                   ),
                   bool_or(
                       state IN ('deferred', 'failed')
                       AND error_class = 'rate_limited'
                   )
              FROM jobs
             WHERE job_type = ANY(%s)
             GROUP BY job_type, state
            """,
            (list(ADMIN_JOB_TYPES),),
        )
        for job_type, state, count, retry_at, is_blocked, is_rate_limited in cur.fetchall():
            counts[job_type][state] = count
            if retry_at is not None:
                current = soonest_retry[job_type]
                soonest_retry[job_type] = retry_at if current is None else min(current, retry_at)
            blocked[job_type] = blocked[job_type] or bool(is_blocked)
            if is_rate_limited:
                block_reason[job_type] = "rate_limited"
            elif is_blocked and block_reason[job_type] is None:
                block_reason[job_type] = "blocked"

    jobs_by_queue: dict[str, list[dict[str, Any]]] = {queue: [] for queue in QUEUE_ORDER}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            WITH ranked AS (
                SELECT id, job_type, subject_type, subject_id, state::text,
                       attempt, max_attempts, retry_at, lease_owner,
                       error_class, error_summary, updated_at,
                       CASE WHEN state = 'running'
                            THEN GREATEST(
                                0, extract(epoch FROM (now() - updated_at))
                            )::bigint
                            ELSE NULL END AS running_for_seconds,
                       row_number() OVER (
                           PARTITION BY job_type
                           ORDER BY CASE state
                                      WHEN 'running' THEN 0
                                      WHEN 'deferred' THEN 1
                                      WHEN 'failed' THEN 2
                                      WHEN 'pending' THEN 3
                                      ELSE 4
                                    END,
                                    updated_at DESC, id DESC
                       ) AS queue_rank
                  FROM jobs
                 WHERE job_type = ANY(%s)
            )
            SELECT id, job_type, subject_type, subject_id, state,
                   attempt, max_attempts, retry_at, lease_owner,
                   error_class, error_summary, updated_at, running_for_seconds
              FROM ranked
             WHERE queue_rank <= 50
             ORDER BY job_type, queue_rank
            """,
            (list(ADMIN_JOB_TYPES),),
        )
        for row in cur.fetchall():
            jobs_by_queue[row["job_type"]].append(dict(row))

    queues = []
    for queue in QUEUE_ORDER:
        queue_counts = counts[queue]
        total = sum(queue_counts.values())
        finished = queue_counts[JobState.SUCCEEDED.value] + queue_counts[JobState.FAILED.value]
        queues.append(
            {
                "job_type": queue,
                "counts": queue_counts,
                "soonest_retry_at": soonest_retry[queue],
                "blocked": blocked[queue],
                "block_reason": block_reason[queue],
                "total": total,
                "finished": finished,
                "jobs": jobs_by_queue[queue],
            }
        )

    heartbeats = Storage(conn).read_heartbeats()
    for heartbeat in heartbeats:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT %s < now() - %s::interval",
                (heartbeat["last_seen_at"], HEARTBEAT_STALE_AFTER),
            )
            row = cur.fetchone()
        heartbeat["status"] = "stale" if row and row[0] else "up"

    if not heartbeats:
        worker_status = "down"
    elif any(item["status"] == "up" for item in heartbeats):
        worker_status = "up"
    else:
        worker_status = "stale"

    return {
        "queues": queues,
        "circuit_open": any(blocked.values()),
        "heartbeats": heartbeats,
        "worker_status": worker_status,
        "heartbeat_stale_seconds": int(HEARTBEAT_STALE_AFTER.total_seconds()),
    }


def queue_metrics(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """Return one hour of simple queue and token metrics for local charts."""
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH bounds AS (
                SELECT date_trunc('minute', now())
                       - (extract(minute FROM now())::int %% %s) * interval '1 minute'
                       AS bucket_end
            ), buckets AS (
                SELECT generate_series(
                    bucket_end - %s::interval + %s::interval,
                    bucket_end,
                    %s::interval
                ) AS bucket
                  FROM bounds
            ), job_totals AS (
                SELECT date_bin(%s::interval, updated_at, timestamptz '2000-01-01') AS bucket,
                       count(*) FILTER (WHERE state = 'succeeded') AS succeeded,
                       count(*) FILTER (WHERE state = 'failed') AS failed
                  FROM jobs, bounds
                 WHERE updated_at >= bucket_end - %s::interval
                   AND job_type = ANY(%s)
                 GROUP BY 1
            ), token_totals AS (
                SELECT date_bin(%s::interval, created_at, timestamptz '2000-01-01') AS bucket,
                       COALESCE(sum(output_tokens), 0)::bigint AS output_tokens
                  FROM artifacts, bounds
                 WHERE created_at >= bucket_end - %s::interval
                 GROUP BY 1
            )
            SELECT buckets.bucket,
                   COALESCE(job_totals.succeeded, 0),
                   COALESCE(job_totals.failed, 0),
                   COALESCE(token_totals.output_tokens, 0)
              FROM buckets
              LEFT JOIN job_totals USING (bucket)
              LEFT JOIN token_totals USING (bucket)
             ORDER BY buckets.bucket
            """,
            (
                METRICS_BUCKET_MINUTES,
                METRICS_WINDOW,
                timedelta(minutes=METRICS_BUCKET_MINUTES),
                timedelta(minutes=METRICS_BUCKET_MINUTES),
                timedelta(minutes=METRICS_BUCKET_MINUTES),
                METRICS_WINDOW,
                list(ADMIN_JOB_TYPES),
                timedelta(minutes=METRICS_BUCKET_MINUTES),
                METRICS_WINDOW,
            ),
        )
        bucket_rows = cur.fetchall()

        cur.execute(
            """
            SELECT job_type, state::text, count(*)
              FROM jobs
             WHERE job_type = ANY(%s)
             GROUP BY job_type, state
            """,
            (list(ADMIN_JOB_TYPES),),
        )
        depth_rows = cur.fetchall()

    queue_depth = {
        queue: {state: 0 for state in JOB_STATES} for queue in QUEUE_ORDER
    }
    for job_type, state, count in depth_rows:
        queue_depth[job_type][state] = count

    buckets = [
        {
            "bucket": bucket,
            "succeeded": succeeded,
            "failed": failed,
            "output_tokens": output_tokens,
        }
        for bucket, succeeded, failed, output_tokens in bucket_rows
    ]
    return {
        "window_minutes": int(METRICS_WINDOW.total_seconds() // 60),
        "bucket_minutes": METRICS_BUCKET_MINUTES,
        "throughput": [
            {"bucket": item["bucket"], "succeeded": item["succeeded"]}
            for item in buckets
        ],
        "queue_depth": queue_depth,
        "outcomes": {
            "succeeded": sum(item["succeeded"] for item in buckets),
            "failed": sum(item["failed"] for item in buckets),
        },
        "token_spend": [
            {"bucket": item["bucket"], "output_tokens": item["output_tokens"]}
            for item in buckets
        ],
    }


def list_ingest_history(
    conn: psycopg.Connection[Any],
    *,
    q: str | None = None,
    status: str | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Newest-first, paginated immutable Add Videos history.

    Searches the original and canonical references plus resolved title/video and
    source identities. The query is read-only: displaying history never queues
    a retry or invokes a provider.
    """
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    if offset < 0:
        raise ValueError("offset must be non-negative")
    conditions: list[str] = []
    params: list[Any] = []
    if status:
        conditions.append(
            "(s.status = %s OR EXISTS (SELECT 1 FROM ingest_submission_items si "
            "WHERE si.submission_id = s.id AND si.status = %s))"
        )
        params.extend((status, status))
    if query := q.strip() if q else "":
        pattern = f"%{query}%"
        conditions.append(
            "(s.raw_input ILIKE %s OR s.canonical_url ILIKE %s OR EXISTS ("
            "SELECT 1 FROM ingest_submission_items si "
            "LEFT JOIN videos v ON v.id = si.video_id "
            "LEFT JOIN playlists p ON p.id = si.playlist_id "
            "WHERE si.submission_id = s.id AND ("
            "si.raw_item_ref ILIKE %s OR si.canonical_url ILIKE %s "
            "OR v.title ILIKE %s OR v.youtube_video_id ILIKE %s "
            "OR p.youtube_ref ILIKE %s OR si.playlist_id::text = %s "
            "OR si.video_id::text = %s OR si.status ILIKE %s)))"
        )
        params.extend((pattern, pattern, pattern, pattern, pattern, pattern, pattern, query, query, pattern))
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT s.id, s.raw_input, s.input_kind, s.canonical_url, s.status,
                   s.failure_summary, s.rerun_of_id, s.is_legacy, s.created_at,
                   count(si.id)::integer AS item_count
              FROM ingest_submissions s
              LEFT JOIN ingest_submission_items si ON si.submission_id = s.id
              {where}
             GROUP BY s.id
             ORDER BY s.created_at DESC, s.id DESC
             LIMIT %s OFFSET %s
            """,
            (*params, limit, offset),
        )
        return [dict(row) for row in cur.fetchall()]


def get_ingest_submission(
    conn: psycopg.Connection[Any], submission_id: int
) -> dict[str, Any] | None:
    """Return one history event and its resolved items, in creation order."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM ingest_submissions WHERE id = %s", (submission_id,))
        submission = cur.fetchone()
        if submission is None:
            return None
        cur.execute(
            """
            SELECT si.*, v.youtube_video_id, v.title AS video_title,
                   p.youtube_ref AS source_ref, p.title AS source_title
              FROM ingest_submission_items si
              LEFT JOIN videos v ON v.id = si.video_id
              LEFT JOIN playlists p ON p.id = si.playlist_id
             WHERE si.submission_id = %s
             ORDER BY si.created_at, si.id
            """,
            (submission_id,),
        )
        result = dict(submission)
        result["items"] = [dict(row) for row in cur.fetchall()]
        return result


def list_sources(
    conn: psycopg.Connection[Any],
    *,
    q: str | None = None,
    source_type: str | None = None,
    active: bool | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Read managed sources with operational state and their latest sync counts."""
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    if offset < 0:
        raise ValueError("offset must be non-negative")
    conditions = ["p.source_type <> 'link_list'"]
    params: list[Any] = []
    if source_type:
        conditions.append("p.source_type = %s")
        params.append(source_type)
    if active is not None:
        conditions.append("p.active = %s")
        params.append(active)
    if query := q.strip() if q else "":
        conditions.append("(p.youtube_ref ILIKE %s OR p.title ILIKE %s)")
        params.extend((f"%{query}%", f"%{query}%"))
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT p.id, p.source_type::text, p.youtube_ref, p.title, p.active,
                   p.last_attempt_at, p.last_success_at, p.last_error,
                   p.next_scheduled_at, p.sync_interval_hours, p.last_synced_at,
                   latest.finished_at AS latest_sync_at,
                   latest.seen_count AS latest_seen,
                   latest.new_count AS latest_new,
                   latest.already_present_count AS latest_already_present,
                   latest.removed_count AS latest_removed,
                   latest.error_class AS latest_error_class,
                   latest.error_summary AS latest_error_summary
              FROM playlists p
              LEFT JOIN LATERAL (
                  SELECT finished_at, seen_count, new_count, already_present_count,
                         removed_count, error_class, error_summary
                    FROM sync_runs
                   WHERE playlist_id = p.id
                   ORDER BY finished_at DESC NULLS LAST, id DESC
                   LIMIT 1
              ) latest ON true
             WHERE {' AND '.join(conditions)}
             ORDER BY p.updated_at DESC, p.id DESC
             LIMIT %s OFFSET %s
            """,
            (*params, limit, offset),
        )
        rows = [dict(row) for row in cur.fetchall()]
    for row in rows:
        if row["source_type"] == "channel" and str(row["youtube_ref"]).startswith("@"):
            row["canonical_url"] = f"https://www.youtube.com/{row['youtube_ref']}/videos"
        else:
            row["canonical_url"] = f"https://www.youtube.com/playlist?list={row['youtube_ref']}"
    return rows


def source_sync_history(
    conn: psycopg.Connection[Any], source_id: int, *, limit: int = DEFAULT_LIMIT
) -> list[dict[str, Any]]:
    """Return append-only synchronization runs for one source."""
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT id, playlist_id, started_at, finished_at, seen_count, new_count,
                   already_present_count, removed_count, cursor, error_class, error_summary
              FROM sync_runs
             WHERE playlist_id = %s
             ORDER BY finished_at DESC NULLS LAST, id DESC
             LIMIT %s
            """,
            (source_id, limit),
        )
        return [dict(row) for row in cur.fetchall()]


def list_videos(
    conn: psycopg.Connection[Any],
    *,
    q: str | None = None,
    facet: str | None = None,
    value: str | None = None,
    limit: int,
    cursor: str | int | None = None,
) -> list[dict[str, Any]]:
    """List summarized videos, newest internal ID first.

    The cursor is the last internal video ID returned by the previous page.
    PostgreSQL full-text search is the intended upgrade once substring matching
    is no longer sufficient at the library's scale.
    """
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    if (facet is None) != (value is None):
        raise ValueError("facet and value must be provided together")
    if facet is not None and facet not in FACETS:
        raise ValueError(f"facet must be one of: {', '.join(FACETS)}")

    parsed_cursor: int | None = None
    if cursor is not None:
        try:
            parsed_cursor = int(cursor)
        except (TypeError, ValueError) as error:
            raise ValueError("cursor must be a positive video ID") from error
        if parsed_cursor < 1:
            raise ValueError("cursor must be a positive video ID")

    conditions: list[str] = []
    params: list[Any] = []
    query = q.strip() if q else ""
    if query:
        # The learning document is the substance; older artifacts still carry the
        # retired summary_detailed field, so both are searched during the overlap.
        conditions.append(
            "(summary.output->>'summary_short' ILIKE %s "
            "OR summary.output->>'learning_document' ILIKE %s "
            "OR summary.output->>'summary_detailed' ILIKE %s)"
        )
        pattern = f"%{query}%"
        params.extend((pattern, pattern, pattern))

    if facet == "topic":
        conditions.append(
            "EXISTS ("
            "SELECT 1 FROM jsonb_array_elements_text("
            "CASE WHEN jsonb_typeof(summary.output->'topics') = 'array' "
            "THEN summary.output->'topics' ELSE '[]'::jsonb END"
            ") AS topic(item) WHERE topic.item = %s)"
        )
        params.append(value)
    elif facet == "purpose":
        conditions.append(
            "(CASE WHEN jsonb_typeof(summary.output->'purpose') = 'array' "
            "THEN (summary.output->'purpose') ? %s "
            "ELSE summary.output->>'purpose' = %s END)"
        )
        params.extend((value, value))
    elif facet == "publisher":
        conditions.append("v.channel_title = %s")
        params.append(value)
    elif facet is not None:
        # The name is interpolated only after validation against CONTENT_FACETS.
        conditions.append(f"summary.output->>'{facet}' = %s")
        params.append(value)

    if parsed_cursor is not None:
        conditions.append("v.id < %s")
        params.append(parsed_cursor)

    where = ""
    if conditions:
        where = "WHERE " + " AND ".join(conditions)

    with conn.cursor() as cur:
        cur.execute(
            f"""
            WITH latest_summaries AS ({_LATEST_SUMMARIES})
            SELECT v.id,
                   COALESCE(NULLIF(btrim(v.title), ''),
                            NULLIF(btrim(summary.output->>'title'), ''),
                            summary.output->>'summary_short',
                            'Untitled video') AS label,
                   COALESCE(summary.output->>'summary_short', '') AS summary_short,
                   summary.output->'topics' AS topics,
                   summary.output->>'language' AS language,
                   v.state::text,
                   NULLIF(btrim(v.channel_title), '') AS publisher
              FROM latest_summaries summary
              JOIN videos v ON v.id = summary.video_id
              {where}
             ORDER BY v.id DESC
             LIMIT %s
            """,
            (*params, limit),
        )
        rows = cur.fetchall()

    return [
        {
            "video_id": row[0],
            "label": row[1],
            "summary_short": row[2],
            "topics": _string_list(row[3]),
            "language": row[4],
            "state": row[5],
            "publisher": row[6],
        }
        for row in rows
    ]


def get_video_detail(
    conn: psycopg.Connection[Any], video_id: int
) -> dict[str, Any] | None:
    """Return one summarized video and its complete viewer-facing read model."""
    with conn.cursor() as cur:
        cur.execute(
            f"""
            WITH latest_summaries AS ({_LATEST_SUMMARIES})
            SELECT v.id, v.youtube_video_id, v.title, v.state::text,
                   summary.output, summary.model, summary.provider,
                   summary.model_options, summary.prompt_version,
                   summary.schema_version, summary.taxonomy_version,
                   NULLIF(btrim(v.channel_title), '') AS publisher, v.channel_id
              FROM latest_summaries summary
              JOIN videos v ON v.id = summary.video_id
             WHERE v.id = %s
            """,
            (video_id,),
        )
        row = cur.fetchone()
    if row is None:
        return None

    output = row[4] if isinstance(row[4], Mapping) else {}
    summary_short = _string(output.get("summary_short"))
    title = _string(output.get("title")).strip()
    return {
        "video_id": row[0],
        "youtube_video_id": row[1],
        "label": _string(row[2]).strip() or title or summary_short or "Untitled video",
        "state": row[3],
        "publisher": row[11],
        "channel_id": row[12],
        "summary_short": summary_short,
        "learning_document": _string(output.get("learning_document")),
        "summary_detailed": _string(output.get("summary_detailed")),
        "sections": _sections(output.get("sections")),
        "topics": _string_list(output.get("topics")),
        "level": _optional_string(output.get("level")),
        "purpose": _string_list(output.get("purpose")),
        "content_type": _optional_string(output.get("content_type")),
        "language": _optional_string(output.get("language")),
        "keywords": _string_list(output.get("keywords")),
        "entities": _entities(output.get("entities")),
        "provenance": {
            "model": row[5],
            "provider": row[6],
            "model_options": row[7] if isinstance(row[7], Mapping) else {},
            "prompt_version": row[8],
            "schema_version": row[9],
            "taxonomy_version": row[10],
        },
    }


def facet_values(conn: psycopg.Connection[Any]) -> dict[str, list[dict[str, Any]]]:
    """Return values actually present in the latest summary for each video."""
    result: dict[str, list[dict[str, Any]]] = {}
    for facet in CONTENT_FACETS:
        if facet in {"topic", "purpose"}:
            key = "topics" if facet == "topic" else facet
            value_rows = f"""
                SELECT summary.video_id, item.value AS value
                  FROM latest_summaries summary
                  CROSS JOIN LATERAL jsonb_array_elements_text(
                    CASE WHEN jsonb_typeof(summary.output->'{key}') = 'array'
                         THEN summary.output->'{key}' ELSE '[]'::jsonb END
                  ) AS item(value)
                UNION
                SELECT summary.video_id, summary.output->>'{key}' AS value
                  FROM latest_summaries summary
                 WHERE jsonb_typeof(summary.output->'{key}') = 'string'
            """
        else:
            value_rows = f"""
                SELECT summary.video_id,
                       NULLIF(btrim(summary.output->>'{facet}'), '') AS value
                  FROM latest_summaries summary
            """

        with conn.cursor() as cur:
            cur.execute(
                f"""
                WITH latest_summaries AS ({_LATEST_SUMMARIES}),
                     facet_rows AS ({value_rows})
                SELECT value, count(DISTINCT video_id)
                  FROM facet_rows
                 WHERE value IS NOT NULL
                 GROUP BY value
                 ORDER BY count(DISTINCT video_id) DESC, lower(value), value
                """
            )
            result[facet] = [
                {"value": value, "count": count} for value, count in cur.fetchall()
            ]

    # Publisher is the deterministic layer: read the channel off the videos row,
    # not the artifact, but count only videos that have a summary to show.
    with conn.cursor() as cur:
        cur.execute(
            f"""
            WITH latest_summaries AS ({_LATEST_SUMMARIES})
            SELECT NULLIF(btrim(v.channel_title), '') AS value,
                   count(DISTINCT summary.video_id)
              FROM latest_summaries summary
              JOIN videos v ON v.id = summary.video_id
             WHERE NULLIF(btrim(v.channel_title), '') IS NOT NULL
             GROUP BY v.channel_title
             ORDER BY count(DISTINCT summary.video_id) DESC, lower(v.channel_title)
            """
        )
        result["publisher"] = [
            {"value": value, "count": count} for value, count in cur.fetchall()
        ]
    return result


def _string(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _optional_string(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _sections(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    sections = []
    for item in value:
        if not isinstance(item, Mapping):
            continue
        start = item.get("start_ms")
        end = item.get("end_ms")
        if not isinstance(start, int) or not isinstance(end, int):
            continue
        sections.append(
            {
                "start_ms": start,
                "end_ms": end,
                "gist": _string(item.get("gist")),
                "topics": _string_list(item.get("topics")),
            }
        )
    return sections


def _entities(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    entities = []
    for item in value:
        if not isinstance(item, Mapping):
            continue
        name = _string(item.get("name"))
        if name:
            entities.append({"kind": _string(item.get("kind")), "name": name})
    return entities
