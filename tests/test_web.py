"""Read-only JSON and HTML viewer tests against PostgreSQL."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from video_library.cli import _arguments_with_default, _build_parser
from video_library.storage import Storage
from video_library import web
from video_library.web import create_app, get_connection


def _summary(
    short: str,
    detailed: str,
    *,
    topics: list[str],
    level: str,
    purpose: list[str],
    content_type: str,
    language: str = "en",
) -> dict[str, Any]:
    return {
        "title": short,
        "summary_short": short,
        "learning_document": f"## Deep notes\n\n- A point drawn from {short.lower()}",
        "summary_detailed": detailed,
        "sections": [
            {
                "start_ms": 5_000,
                "end_ms": 65_000,
                "gist": f"A section from {short.lower()}",
                "topics": topics[:1],
            }
        ],
        "topics": topics,
        "entities": [{"kind": "tool", "name": "Example Tool"}],
        "keywords": ["example", "viewer"],
        "content_type": content_type,
        "level": level,
        "purpose": purpose,
        "language": language,
    }


def _seed_summary(
    conn: psycopg.Connection[Any],
    index: int,
    output: dict[str, Any],
    *,
    channel_title: str | None = None,
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO videos (youtube_video_id, state, channel_title)
            VALUES (%s, 'complete', %s)
            RETURNING id
            """,
            (f"viewer-test-{index}", channel_title),
        )
        row = cur.fetchone()
    assert row is not None
    video_id = row[0]
    Storage(conn).save_artifact(
        video_id=video_id,
        artifact_type="summary",
        input_hash=f"viewer-input-{index}",
        model="test-model",
        provider="test-provider",
        model_options={"reasoning_effort": "test"},
        prompt_version="test-prompt",
        schema_version="test-schema",
        taxonomy_version="test-taxonomy",
        output=output,
    )
    return video_id


@pytest.fixture
def seeded_library(conn: psycopg.Connection[Any]) -> dict[str, int]:
    first = _seed_summary(
        conn,
        1,
        _summary(
            "Automation for small teams",
            "A practical guide to orchard workflows and reliable agents.",
            topics=["automation", "agents"],
            level="advanced",
            purpose=["learning", "application"],
            content_type="tutorial",
        ),
        channel_title="Orchard Labs",
    )
    second = _seed_summary(
        conn,
        2,
        _summary(
            "A careful cooking review",
            "Kitchen techniques, equipment choices, and recipe tradeoffs.",
            topics=["cooking"],
            level="beginner",
            purpose=["decision_making"],
            content_type="review",
        ),
        channel_title="Kitchen Notes",
    )
    return {"first": first, "second": second}


@pytest.fixture
def client(conn: psycopg.Connection[Any]) -> Generator[TestClient]:
    app = create_app("unused-when-overridden")

    def same_test_connection() -> Generator[psycopg.Connection[Any]]:
        yield conn

    app.dependency_overrides[get_connection] = same_test_connection
    with TestClient(app) as test_client:
        yield test_client


def test_json_endpoints_have_the_documented_shapes(
    client: TestClient, seeded_library: dict[str, int]
) -> None:
    stats = client.get("/api/stats")
    assert stats.status_code == 200
    assert stats.json() == {
        "videos": 2,
        "transcripts": 0,
        "summaries": 2,
        "pending_jobs": 0,
    }

    videos = client.get("/api/videos")
    assert videos.status_code == 200
    cards = videos.json()
    assert len(cards) == 2
    assert set(cards[0]) == {
        "video_id",
        "label",
        "summary_short",
        "topics",
        "language",
        "state",
        "publisher",
    }

    facets = client.get("/api/facets")
    assert facets.status_code == 200
    facet_data = facets.json()
    assert set(facet_data) == {
        "topic",
        "level",
        "purpose",
        "content_type",
        "language",
        "publisher",
    }
    assert {item["value"] for item in facet_data["topic"]} == {
        "agents",
        "automation",
        "cooking",
    }
    assert {item["value"] for item in facet_data["publisher"]} == {
        "Orchard Labs",
        "Kitchen Notes",
    }
    assert all(set(item) == {"value", "count"} for values in facet_data.values() for item in values)

    detail = client.get(f"/api/videos/{seeded_library['first']}")
    assert detail.status_code == 200
    record = detail.json()
    assert record["video_id"] == seeded_library["first"]
    assert record["summary_short"] == "Automation for small teams"
    assert record["purpose"] == ["learning", "application"]
    assert record["sections"] == [
        {
            "start_ms": 5_000,
            "end_ms": 65_000,
            "gist": "A section from automation for small teams",
            "topics": ["automation"],
        }
    ]
    assert record["publisher"] == "Orchard Labs"
    assert record["provenance"]["model"] == "test-model"
    assert record["provenance"]["prompt_version"] == "test-prompt"
    assert record["provenance"]["taxonomy_version"] == "test-taxonomy"


def test_search_facets_and_cursor_actually_narrow_results(
    client: TestClient, seeded_library: dict[str, int]
) -> None:
    searched = client.get("/api/videos", params={"q": "ORCHARD"}).json()
    assert [item["video_id"] for item in searched] == [seeded_library["first"]]

    by_topic = client.get(
        "/api/videos", params={"facet": "topic", "value": "cooking"}
    ).json()
    assert [item["video_id"] for item in by_topic] == [seeded_library["second"]]

    by_purpose = client.get(
        "/api/videos", params={"facet": "purpose", "value": "application"}
    ).json()
    assert [item["video_id"] for item in by_purpose] == [seeded_library["first"]]

    by_publisher = client.get(
        "/api/videos", params={"facet": "publisher", "value": "Kitchen Notes"}
    ).json()
    assert [item["video_id"] for item in by_publisher] == [seeded_library["second"]]

    page_after_newest = client.get(
        "/api/videos", params={"cursor": seeded_library["second"]}
    ).json()
    assert [item["video_id"] for item in page_after_newest] == [seeded_library["first"]]

    invalid = client.get("/api/videos", params={"facet": "unknown", "value": "x"})
    assert invalid.status_code == 400


def test_unknown_video_is_404_for_json_and_html(
    client: TestClient, seeded_library: dict[str, int]
) -> None:
    unknown = max(seeded_library.values()) + 100_000
    assert client.get(f"/api/videos/{unknown}").status_code == 404
    assert client.get(f"/video/{unknown}").status_code == 404


def test_html_pages_render_htmx_filters_and_formatted_timestamps(
    client: TestClient, seeded_library: dict[str, int]
) -> None:
    library = client.get("/")
    assert library.status_code == 200
    assert 'hx-target="#results"' in library.text
    assert "/static/htmx.min.js" in library.text
    assert "Automation for small teams" in library.text

    fragment = client.get(
        "/",
        params={"facet": "topic", "value": "automation"},
        headers={"HX-Request": "true"},
    )
    assert fragment.status_code == 200
    assert '<section id="results"' in fragment.text
    assert "<!doctype html>" not in fragment.text
    assert "A careful cooking review" not in fragment.text

    detail = client.get(f"/video/{seeded_library['first']}")
    assert detail.status_code == 200
    assert "00:05–01:05" in detail.text
    assert "Open at timestamp" in detail.text
    assert "test-prompt" in detail.text
    # The learning document is Markdown, rendered to HTML server-side.
    assert "Learning document" in detail.text
    assert "<h2>Deep notes</h2>" in detail.text


def test_get_endpoints_do_not_change_database_counts(
    client: TestClient,
    conn: psycopg.Connection[Any],
    seeded_library: dict[str, int],
) -> None:
    tables = ("videos", "transcripts", "artifacts", "jobs", "taxonomy_proposals")

    def counts() -> dict[str, int]:
        result = {}
        with conn.cursor() as cur:
            for table in tables:
                cur.execute(f"SELECT count(*) FROM {table}")
                row = cur.fetchone()
                assert row is not None
                result[table] = row[0]
        return result

    before = counts()
    requests = [
        "/api/stats",
        "/api/videos",
        "/api/videos?q=orchard",
        "/api/videos?facet=topic&value=automation",
        f"/api/videos/{seeded_library['first']}",
        "/api/facets",
        "/",
        f"/video/{seeded_library['first']}",
    ]
    for path in requests:
        assert client.get(path).status_code == 200
    assert counts() == before


def test_default_database_dependency_blocks_writes(
    migrated_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def attempted_write(conn: psycopg.Connection[Any]) -> dict[str, int]:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO videos (youtube_video_id) VALUES (%s)",
                ("-".join(("viewer", "write", "probe")),),
            )
        return {}

    monkeypatch.setattr(web, "read_library_stats", attempted_write)
    with TestClient(create_app(migrated_dsn)) as default_client:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            default_client.get("/api/stats")


def test_serve_defaults_to_loopback_and_rejects_public_interfaces() -> None:
    assert _arguments_with_default([]) == ["serve"]
    args = _build_parser().parse_args(["serve"])
    assert args.host == "127.0.0.1"
    assert args.port == 8000

    with pytest.raises(SystemExit):
        _build_parser().parse_args(["serve", "--host", "0.0.0.0"])


def test_source_sync_due_cli_is_bounded() -> None:
    args = _build_parser().parse_args(["source-sync-due", "--limit", "25"])
    assert args.command == "source-sync-due"
    assert args.limit == 25
