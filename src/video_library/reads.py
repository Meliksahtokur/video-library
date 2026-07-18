"""Read-only queries for the library viewer.

This module is the operation boundary shared by HTML and JSON callers. It owns
all schema, filtering, and pagination knowledge; the web facade only maps HTTP
inputs to these functions and serializes their plain-data results.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import psycopg

# Content facets live in the LLM artifact; publisher is the deterministic layer on
# the videos row (taxonomy.md §0). Both are filterable, so both are FACETS, but they
# read from different places.
CONTENT_FACETS = ("topic", "level", "purpose", "content_type", "language")
FACETS = (*CONTENT_FACETS, "publisher")
DEFAULT_LIMIT = 50
MAX_LIMIT = 200

_LATEST_SUMMARIES = """
    SELECT DISTINCT ON (video_id)
           id, video_id, output, model, provider, model_options,
           prompt_version, schema_version, taxonomy_version, created_at
      FROM artifacts
     WHERE artifact_type = 'summary'
     ORDER BY video_id, created_at DESC, id DESC
"""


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
