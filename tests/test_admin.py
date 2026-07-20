"""Control-panel writes and observability against real PostgreSQL."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncGenerator, Generator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from video_library import web
from video_library.adapters import registry
from video_library.fakes import segments
from video_library.models import DiscoveredVideo, TranscriptResult, TranscriptStatus
from video_library.reads import queue_metrics, queue_status
from video_library.storage import Storage
from video_library.web import create_app, get_connection, get_write_connection

pytestmark = pytest.mark.postgres


def _count(conn: psycopg.Connection[Any], table: str) -> int:
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 - fixed test literals
        row = cur.fetchone()
    assert row is not None
    return row[0]


def _channel_titles(conn: psycopg.Connection[Any]) -> list[str | None]:
    with conn.cursor() as cur:
        cur.execute("SELECT channel_title FROM videos ORDER BY id")
        return [row[0] for row in cur.fetchall()]


def _write_invariants(conn: psycopg.Connection[Any]) -> tuple[int, list[str | None]]:
    return _count(conn, "artifacts"), _channel_titles(conn)


def _seed_video(
    storage: Storage,
    youtube_id: str,
    *,
    channel_title: str | None = None,
) -> int:
    video_id, created = storage.upsert_video(
        DiscoveredVideo(youtube_video_id=youtube_id, channel_title=channel_title)
    )
    assert created
    return video_id


def _save_transcript(storage: Storage, video_id: int) -> str:
    result = TranscriptResult(
        status=TranscriptStatus.FOUND,
        provider="admin-test",
        provider_version="1",
        language="en",
        is_generated=False,
        segments=segments("control panel transcript"),
    )
    storage.save_transcript(video_id=video_id, result=result)
    assert result.transcript_hash is not None
    return result.transcript_hash


@pytest.fixture
def admin_client(conn: psycopg.Connection[Any]) -> Generator[TestClient]:
    app = create_app("unused-when-overridden")

    def same_test_connection() -> Generator[psycopg.Connection[Any]]:
        yield conn

    app.dependency_overrides[get_connection] = same_test_connection
    app.dependency_overrides[get_write_connection] = same_test_connection
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client


def test_ingest_enqueues_both_cheap_jobs_and_is_idempotent(
    admin_client: TestClient, conn: psycopg.Connection[Any]
) -> None:
    before = _write_invariants(conn)
    refs = "aaaaaaaaaaa\nbbbbbbbbbbb"

    first = admin_client.post("/admin/ingest", data={"refs": refs})
    assert first.status_code == 200
    assert "Ingested 2: 2 new, 0 already present." in first.text
    assert _write_invariants(conn) == (before[0], [None, None])

    second = admin_client.post("/admin/ingest", data={"refs": refs})
    assert second.status_code == 200
    assert "Ingested 2: 0 new, 2 already present." in second.text
    assert _write_invariants(conn) == (before[0], [None, None])

    with conn.cursor() as cur:
        cur.execute("SELECT job_type, count(*) FROM jobs GROUP BY job_type ORDER BY job_type")
        assert cur.fetchall() == [("fetch_metadata", 2), ("fetch_transcript", 2)]


def test_agents_panel_and_selection(admin_client: TestClient, conn: psycopg.Connection[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: "/bin/codex")
    response = admin_client.get("/admin/agents")
    assert response.status_code == 200
    assert "gpt-5.6-sol" in response.text
    saved = admin_client.post(
        "/admin/agents/select",
        data={"agent": "codex", "model": "gpt-5.6-terra", "reasoning_effort": "medium"},
    )
    assert saved.status_code == 200
    assert "Saved. Restart the worker to apply." in saved.text
    with conn.cursor() as cur:
        cur.execute("SELECT key, value #>> '{}' FROM app_settings ORDER BY key")
        assert cur.fetchall() == [
            ("llm.agent", "codex"), ("llm.model", "gpt-5.6-terra"),
            ("llm.reasoning_effort", "medium"),
        ]
    for invalid_data in (
        {"agent": "bad", "model": "gpt-5.6-sol", "reasoning_effort": "medium"},
        {"agent": "codex", "model": "bad", "reasoning_effort": "medium"},
        {"agent": "codex", "model": "gpt-5.6-sol", "reasoning_effort": "bad"},
    ):
        invalid = admin_client.post("/admin/agents/select", data=invalid_data)
        assert invalid.status_code == 200
        assert 'role="alert"' in invalid.text
        assert _count(conn, "app_settings") == 3
    conn.execute("DELETE FROM app_settings")
    conn.commit()


def test_agents_panel_explains_when_no_cli_is_discovered(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: None)
    response = admin_client.get("/admin/agents")
    assert response.status_code == 200
    assert "No agent CLI found on PATH" in response.text


def test_agents_panel_renders_selected_agent_models_and_efforts(
    admin_client: TestClient, conn: psycopg.Connection[Any],
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: with two agents discovered and the non-first one selected,
    the rendered model and effort ``<option>`` sets must belong to the
    selected agent, not to ``discovered[0]``.

    This test fails against the original ``discovered[0].models`` template
    when ``hermes`` is saved and ``codex`` is first in the discovered
    mapping.
    """
    import json
    catalogue = tmp_path / "ollama_cloud_models_cache.json"
    catalogue.write_text(json.dumps({"models": ["hermes-alpha", "hermes-beta"]}), encoding="utf-8")
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(catalogue))
    monkeypatch.setattr(
        registry.shutil, "which",
        lambda binary: f"/bin/{binary}" if binary in ("hermes", "codex") else None,
    )
    # Codex is intentionally the first discovered agent. Hermes is the
    # selected one. Before the fix, the page would render Codex's models
    # and efforts inside the form, then the form would have posted a
    # "codex" agent and a Hermes-only "hermes-alpha" model — and the
    # server-side validation would reject it.
    storage = Storage(conn)
    storage.set_agent_selection(agent="hermes", model="hermes-alpha", reasoning_effort="low")
    response = admin_client.get("/admin/agents")
    assert response.status_code == 200
    text = response.text
    # The model select must contain Hermes-only models and NOT Codex's
    # models in the rendered <option> list.
    assert "hermes-alpha" in text
    assert "hermes-beta" in text
    # Codex reasoning efforts include "minimal" and "xhigh" which Hermes
    # does not. With the bug, those would have rendered under the Hermes
    # selection.
    assert 'value="minimal"' not in text
    # Hermes's "low" effort must be rendered and selected.
    assert 'value="low"' in text
    # The selected agent is highlighted in the dropdown.
    assert '<option value="hermes" selected>hermes</option>' in text
    # Hermes's selected model is the one that comes back marked.
    assert '<option value="hermes-alpha" selected>hermes-alpha</option>' in text


def test_agents_panel_catalog_json_includes_every_discovered_agent(
    admin_client: TestClient, conn: psycopg.Connection[Any],
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: the ``data-agent-catalog`` payload must describe every
    *discovered* agent, not just the ones in the import-time ``AGENT_SPECS``.

    ``admin.js`` repopulates the model and effort selects from this JSON when
    the agent dropdown changes. Hermes's spec is built at discovery time and
    never appears in ``AGENT_SPECS``, so building the catalog from the static
    dict left the browser unable to switch to Hermes: the agent option was
    selectable but its models were absent, so the model select stayed on
    Codex's list. This test fails against the ``AGENT_SPECS.items()`` version.
    """
    import json
    catalogue = tmp_path / "ollama_cloud_models_cache.json"
    catalogue.write_text(json.dumps({"models": ["hermes-alpha", "hermes-beta"]}), encoding="utf-8")
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(catalogue))
    monkeypatch.setattr(
        registry.shutil, "which",
        lambda binary: f"/bin/{binary}" if binary in ("hermes", "codex") else None,
    )
    response = admin_client.get("/admin/agents")
    assert response.status_code == 200

    match = re.search(
        r'<script type="application/json" data-agent-catalog>(.*?)</script>',
        response.text,
        re.DOTALL,
    )
    assert match is not None, "the agent catalog script block is missing"
    catalog = json.loads(match.group(1))

    assert set(catalog) == {"codex", "hermes"}, (
        f"catalog must cover every discovered agent; got {sorted(catalog)}"
    )
    assert catalog["hermes"]["models"] == ["hermes-alpha", "hermes-beta"]
    assert catalog["hermes"]["reasoning_efforts"] == ["low", "medium", "high"]


def test_agents_select_rejects_hermes_model_not_in_catalogue(
    admin_client: TestClient, conn: psycopg.Connection[Any],
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An invalid Hermes model must not write to app_settings."""
    import json
    catalogue = tmp_path / "ollama_cloud_models_cache.json"
    catalogue.write_text(json.dumps({"models": ["hermes-alpha"]}), encoding="utf-8")
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(catalogue))
    monkeypatch.setattr(
        registry.shutil, "which",
        lambda binary: f"/bin/{binary}" if binary in ("hermes", "codex") else None,
    )
    response = admin_client.post(
        "/admin/agents/select",
        data={"agent": "hermes", "model": "not-in-catalogue", "reasoning_effort": "low"},
    )
    assert response.status_code == 200
    assert 'role="alert"' in response.text
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM app_settings")
        row = cur.fetchone()
    assert row is not None and row[0] == 0


def test_agents_select_writes_hermes_when_valid(
    admin_client: TestClient, conn: psycopg.Connection[Any],
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    catalogue = tmp_path / "ollama_cloud_models_cache.json"
    catalogue.write_text(json.dumps({"models": ["hermes-alpha"]}), encoding="utf-8")
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(catalogue))
    monkeypatch.setattr(
        registry.shutil, "which",
        lambda binary: f"/bin/{binary}" if binary in ("hermes", "codex") else None,
    )
    response = admin_client.post(
        "/admin/agents/select",
        data={"agent": "hermes", "model": "hermes-alpha", "reasoning_effort": "medium"},
    )
    assert response.status_code == 200
    assert "Saved. Restart the worker to apply." in response.text
    with conn.cursor() as cur:
        cur.execute("SELECT key, value #>> '{}' FROM app_settings WHERE key LIKE 'llm.%' AND key NOT LIKE 'llm.active.%' ORDER BY key")
        assert cur.fetchall() == [
            ("llm.agent", "hermes"),
            ("llm.model", "hermes-alpha"),
            ("llm.reasoning_effort", "medium"),
        ]


def test_ingest_queues_a_public_playlist_without_network_work_in_the_request(
    admin_client: TestClient, conn: psycopg.Connection[Any]
) -> None:
    videos_before = _count(conn, "videos")
    playlists_before = _count(conn, "playlists")

    response = admin_client.post(
        "/admin/ingest",
        data={"refs": "https://youtube.com/playlist?list=PLaVnBFBK4PI4&si=tracking"},
    )

    assert response.status_code == 200
    assert "Queued 1 source sync." in response.text
    assert _count(conn, "videos") == videos_before
    assert _count(conn, "playlists") == playlists_before + 1
    with conn.cursor() as cur:
        cur.execute(
            "SELECT job_type, subject_type, state::text FROM jobs WHERE job_type = 'sync_source'"
        )
        assert cur.fetchone() == ("sync_source", "playlist", "pending")


def test_ingest_shows_a_visible_validation_error_without_writing(
    admin_client: TestClient, conn: psycopg.Connection[Any]
) -> None:
    before = (_count(conn, "videos"), _count(conn, "playlists"), _count(conn, "jobs"))

    response = admin_client.post(
        "/admin/ingest",
        data={"refs": "https://example.com/not-youtube"},
    )

    assert response.status_code == 200
    assert 'role="alert"' in response.text
    assert "Paste a YouTube video, public playlist, or public channel URL/ID/handle." in response.text
    assert (_count(conn, "videos"), _count(conn, "playlists"), _count(conn, "jobs")) == before


def test_reenrich_uses_latest_hash_once_and_never_executes_it(
    admin_client: TestClient, conn: psycopg.Connection[Any], storage: Storage
) -> None:
    video_id = _seed_video(storage, "ccccccccccc")
    transcript_hash = _save_transcript(storage, video_id)
    before = _write_invariants(conn)

    first = admin_client.post(f"/admin/videos/{video_id}/reenrich")
    assert first.status_code == 200
    assert "Enrichment queued." in first.text
    assert _write_invariants(conn) == before

    second = admin_client.post(f"/admin/videos/{video_id}/reenrich")
    assert second.status_code == 200
    assert "No new enrichment job was queued." in second.text
    assert _write_invariants(conn) == before

    with conn.cursor() as cur:
        cur.execute(
            "SELECT job_type, input_hash, count(*) FROM jobs GROUP BY job_type, input_hash"
        )
        assert cur.fetchone() == ("enrich_video", transcript_hash, 1)


def test_metadata_backfill_only_enqueues_missing_publishers(
    admin_client: TestClient, conn: psycopg.Connection[Any], storage: Storage
) -> None:
    missing_one = _seed_video(storage, "ddddddddddd")
    missing_two = _seed_video(storage, "eeeeeeeeeee")
    _seed_video(storage, "fffffffffff", channel_title="Known Publisher")
    before = _write_invariants(conn)

    response = admin_client.post("/admin/metadata/backfill")
    assert response.status_code == 200
    assert "Queued 2 metadata jobs." in response.text
    assert _write_invariants(conn) == before

    with conn.cursor() as cur:
        cur.execute("SELECT subject_id FROM jobs WHERE job_type = 'fetch_metadata' ORDER BY subject_id")
        assert [row[0] for row in cur.fetchall()] == [missing_one, missing_two]


def test_queue_reset_moves_known_failed_and_deferred_jobs_to_due(
    admin_client: TestClient, conn: psycopg.Connection[Any], storage: Storage
) -> None:
    first_video = _seed_video(storage, "ggggggggggg")
    second_video = _seed_video(storage, "hhhhhhhhhhh")
    first_job = storage.enqueue(
        job_type="fetch_transcript", subject_type="video", subject_id=first_video
    )
    second_job = storage.enqueue(
        job_type="fetch_transcript", subject_type="video", subject_id=second_video
    )
    assert first_job is not None and second_job is not None
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE jobs
               SET state = CASE WHEN id = %s THEN 'deferred'::job_state ELSE 'failed'::job_state END,
                   retry_at = now() + interval '6 hours', error_class = 'blocked'
             WHERE id IN (%s, %s)
            """,
            (first_job, first_job, second_job),
        )
    before = _write_invariants(conn)

    response = admin_client.post("/admin/queue/reset", data={"queue": "fetch_transcript"})
    assert response.status_code == 200
    assert "Moved 2 fetch_transcript jobs to due." in response.text
    assert _write_invariants(conn) == before

    with conn.cursor() as cur:
        cur.execute(
            "SELECT state::text, retry_at <= now() FROM jobs WHERE id IN (%s, %s) ORDER BY id",
            (first_job, second_job),
        )
        assert cur.fetchall() == [("pending", True), ("pending", True)]

    bogus = admin_client.post("/admin/queue/reset", data={"queue": "bogus"})
    assert bogus.status_code == 400
    assert _write_invariants(conn) == before


def test_queue_reset_reopens_only_newest_terminal_history(storage: Storage) -> None:
    video_id = _seed_video(storage, "lllllllllll")
    first = storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)
    assert first is not None
    with storage._conn.cursor() as cur:  # noqa: SLF001 - construct terminal history
        cur.execute("UPDATE jobs SET state = 'failed' WHERE id = %s", (first,))
    second = storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)
    assert second is not None
    with storage._conn.cursor() as cur:  # noqa: SLF001 - construct terminal history
        cur.execute("UPDATE jobs SET state = 'failed' WHERE id = %s", (second,))

    assert storage.mark_queue_due("enrich_video") == 1
    with storage._conn.cursor() as cur:  # noqa: SLF001 - assert exact history state
        cur.execute("SELECT id, state::text FROM jobs ORDER BY id")
        assert cur.fetchall() == [(first, "failed"), (second, "pending")]


def test_queue_status_reports_open_circuit_and_stale_worker(
    conn: psycopg.Connection[Any], storage: Storage
) -> None:
    video_id = _seed_video(storage, "iiiiiiiiiii")
    job_id = storage.enqueue(
        job_type="fetch_transcript", subject_type="video", subject_id=video_id
    )
    assert job_id is not None
    storage.upsert_heartbeat("stale-worker", queue="fetch_transcript", note="polling")
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE jobs SET state = 'deferred', error_class = 'blocked' WHERE id = %s",
            (job_id,),
        )
        cur.execute(
            "UPDATE worker_heartbeats SET last_seen_at = now() - interval '10 minutes' "
            "WHERE worker_id = 'stale-worker'"
        )

    status = queue_status(conn)
    assert status["circuit_open"] is True
    assert status["worker_status"] == "stale"
    assert status["heartbeats"][0]["status"] == "stale"
    transcript_queue = next(
        queue for queue in status["queues"] if queue["job_type"] == "fetch_transcript"
    )
    assert transcript_queue["blocked"] is True
    assert transcript_queue["block_reason"] == "blocked"
    assert transcript_queue["counts"]["deferred"] == 1


def test_queue_metrics_has_chart_ready_shape(
    conn: psycopg.Connection[Any], storage: Storage
) -> None:
    video_id = _seed_video(storage, "jjjjjjjjjjj")
    job_id = storage.enqueue(job_type="enrich_video", subject_type="video", subject_id=video_id)
    assert job_id is not None
    storage.complete(job_id)
    storage.save_artifact(
        video_id=video_id,
        artifact_type="summary",
        input_hash="admin-metric-input",
        model="test-model",
        provider="test-provider",
        prompt_version="test-prompt",
        schema_version="test-schema",
        taxonomy_version="test-taxonomy",
        output={"summary_short": "Synthetic test output"},
        output_tokens=37,
    )

    metrics = queue_metrics(conn)
    assert set(metrics) == {
        "window_minutes",
        "bucket_minutes",
        "throughput",
        "queue_depth",
        "outcomes",
        "token_spend",
    }
    assert metrics["window_minutes"] == 60
    assert len(metrics["throughput"]) == 12
    assert len(metrics["token_spend"]) == 12
    assert set(metrics["queue_depth"]) == {
        "sync_source",
        "fetch_transcript",
        "fetch_metadata",
        "enrich_video",
    }
    assert metrics["queue_depth"]["enrich_video"]["succeeded"] == 1
    assert metrics["outcomes"]["succeeded"] == 1
    assert sum(item["output_tokens"] for item in metrics["token_spend"]) == 37


def test_admin_dashboard_is_separate_and_uses_only_local_assets(
    admin_client: TestClient,
) -> None:
    dashboard = admin_client.get("/admin")
    assert dashboard.status_code == 200
    assert 'hx-trigger="every 3s, queueRefresh"' in dashboard.text
    assert "hx-confirm=" in dashboard.text
    assert "/static/admin/chart.min.js" in dashboard.text
    assert "/static/admin/admin.js" in dashboard.text
    assert 'hx-post="/admin/worker/' in dashboard.text
    assert "data-open-worker-logs" in dashboard.text
    assert 'data-job-details="fetch_transcript"' in dashboard.text
    assert 'data-expandable="fetch_transcript-jobs"' in dashboard.text
    assert 'data-expandable="throughput-chart"' in dashboard.text
    assert "cdn" not in dashboard.text.lower()
    assert 'href="/admin/history"' in dashboard.text
    assert 'href="/admin/sources"' in dashboard.text

    public = admin_client.get("/")
    assert public.status_code == 200
    assert 'href="/admin">Admin panel</a>' in public.text
    assert "/static/admin/admin.js" not in public.text
    assert "/static/admin/chart.min.js" not in public.text


def test_admin_history_preserves_raw_url_searches_and_reruns(
    admin_client: TestClient, conn: psycopg.Connection[Any]
) -> None:
    raw = "https://youtu.be/aaaaaaaaaaa?feature=shared"
    assert admin_client.post("/admin/ingest", data={"refs": raw}).status_code == 200

    history = admin_client.get("/admin/history", params={"q": "aaaaaaaaaaa"})
    assert history.status_code == 200
    assert raw in history.text
    assert "https://www.youtube.com/watch?v=aaaaaaaaaaa" in history.text
    assert "Run again" in history.text

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT s.id, i.video_id
              FROM ingest_submissions s
              JOIN ingest_submission_items i ON i.submission_id = s.id
             WHERE s.raw_input = %s
            """,
            (raw,),
        )
        submission_id, video_id = cur.fetchone()
    rerun = admin_client.post(
        f"/admin/history/{submission_id}/videos/{video_id}/rerun"
    )
    assert rerun.status_code == 200
    assert "Video rerun: already active." in rerun.text


def test_admin_channel_source_is_managed_and_sync_now_is_enqueue_only(
    admin_client: TestClient, conn: psycopg.Connection[Any]
) -> None:
    response = admin_client.post(
        "/admin/ingest",
        data={"refs": "https://www.youtube.com/@Video_Library/videos"},
    )
    assert response.status_code == 200
    assert "Queued 1 source sync." in response.text

    sources = admin_client.get("/admin/sources", params={"q": "video_library"})
    assert sources.status_code == 200
    assert "https://www.youtube.com/@video_library/videos" in sources.text
    assert "Sync now" in sources.text
    assert "every 12 hours" in sources.text

    with conn.cursor() as cur:
        cur.execute("SELECT id FROM playlists WHERE youtube_ref = '@video_library'")
        source_id = cur.fetchone()[0]
    sync = admin_client.post(f"/admin/sources/{source_id}/sync")
    assert sync.status_code == 200
    assert "Sync request: already active." in sync.text


def test_non_loopback_origin_and_host_are_forbidden(
    admin_client: TestClient, conn: psycopg.Connection[Any]
) -> None:
    before = _write_invariants(conn)
    origin = admin_client.post(
        "/admin/ingest",
        data={"refs": "kkkkkkkkkkk"},
        headers={"Origin": "https://example.invalid"},
    )
    assert origin.status_code == 403
    assert _write_invariants(conn) == before

    host = admin_client.post(
        "/admin/metadata/backfill",
        headers={"Host": "example.invalid"},
    )
    assert host.status_code == 403
    assert _write_invariants(conn) == before


def test_logs_endpoint_is_sse_and_loopback_guarded(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def finite_log_stream() -> AsyncGenerator[str, None]:
        yield "data: synthetic daemon line\n\n"

    monkeypatch.setattr(web, "stream_worker_logs", finite_log_stream)
    response = admin_client.get("/admin/logs")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")

    forbidden = admin_client.get("/admin/logs", headers={"Host": "example.invalid"})
    assert forbidden.status_code == 403


def test_log_stream_shows_current_run_then_follows_service_restarts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands: list[list[str]] = []

    async def finite_process(command: list[str]) -> AsyncGenerator[str, None]:
        commands.append(command)
        yield "history" if "_SYSTEMD_INVOCATION_ID=current-run" in command else "live"

    monkeypatch.setattr(web.shutil, "which", lambda _name: "/usr/bin/journalctl")
    monkeypatch.setattr(web, "worker_service_invocation_id", lambda: "current-run")
    monkeypatch.setattr(web, "_stream_process", finite_process)

    async def collect() -> list[str]:
        return [event async for event in web.stream_worker_logs()]

    events = asyncio.run(collect())

    assert "data: history\n\n" in events
    assert "event: notice\ndata: following worker activity across restarts\n\n" in events
    assert "data: live\n\n" in events
    assert "-f" not in commands[0]
    assert commands[1][commands[1].index("-u") + 1] == "video-library-worker.service"
    assert commands[1][commands[1].index("-n") + 1] == "0"


def test_worker_controls_are_loopback_guarded_and_report_result(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, str]] = []

    def fake_control(action: str, *, dsn: str) -> str:
        calls.append((action, dsn))
        return "Worker started and automatic recovery enabled."

    monkeypatch.setattr(web, "control_worker_service", fake_control)
    response = admin_client.post("/admin/worker/start")
    assert response.status_code == 200
    assert "Worker started and automatic recovery enabled." in response.text
    assert calls == [("start", "unused-when-overridden")]

    forbidden = admin_client.post(
        "/admin/worker/restart",
        headers={"Origin": "https://example.invalid"},
    )
    assert forbidden.status_code == 403
    assert calls == [("start", "unused-when-overridden")]

    unknown = admin_client.post("/admin/worker/destroy")
    assert unknown.status_code == 404


def test_stale_worker_records_can_be_removed_from_panel(
    admin_client: TestClient, conn: psycopg.Connection[Any], storage: Storage
) -> None:
    storage.upsert_heartbeat("abandoned-worker", note="stopped")
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE worker_heartbeats SET last_seen_at = now() - interval '10 minutes' "
            "WHERE worker_id = 'abandoned-worker'"
        )

    response = admin_client.post("/admin/workers/prune")
    assert response.status_code == 200
    assert "Removed 1 stale worker records." in response.text
    assert storage.read_heartbeats() == []
