"""Local HTTP facade for the public viewer and separate control panel."""

from __future__ import annotations

import asyncio
import ipaddress
import os
import shutil
from collections.abc import Generator
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qs, urlsplit

import markdown as markdown_lib
import psycopg
from markupsafe import Markup
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from video_library import db
from video_library.reads import DEFAULT_LIMIT, FACETS
from video_library.reads import agent_settings as read_agent_settings
from video_library.reads import facet_values as read_facet_values
from video_library.reads import get_video_detail as read_video_detail
from video_library.reads import get_ingest_submission as read_ingest_submission
from video_library.reads import library_stats as read_library_stats
from video_library.reads import list_ingest_history as read_ingest_history
from video_library.reads import list_sources as read_sources
from video_library.reads import list_videos as read_videos
from video_library.reads import queue_metrics as read_queue_metrics
from video_library.reads import queue_status as read_queue_status
from video_library.reads import source_sync_history as read_source_sync_history
from video_library.services import (
    enqueue_metadata_backfill,
    enqueue_reenrich,
    ingest_refs,
    partition_ingest_refs,
    queue_source_sync,
    rerun_source,
    rerun_video,
)
from video_library.storage import Storage
from video_library.adapters.registry import discover_agents
from video_library.worker_service import (
    UNIT_NAME,
    WorkerServiceError,
    control_worker_service,
    worker_service_invocation_id,
    worker_service_status,
)

WEB_ROOT = Path(__file__).parent
templates = Jinja2Templates(directory=WEB_ROOT / "templates")


def format_timestamp(milliseconds: int) -> str:
    """Format a non-negative millisecond offset as mm:ss or h:mm:ss."""
    seconds = max(0, milliseconds) // 1000
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def render_markdown(text: str | None) -> Markup:
    """Render the learning document's Markdown to HTML.

    The content is the user's own, served only to their local browser, so raw
    HTML in the source is rendered as-is rather than sanitized.
    """
    if not text:
        return Markup("")
    html = markdown_lib.markdown(
        text, extensions=["extra", "sane_lists", "smarty"], output_format="html"
    )
    return Markup(html)


templates.env.filters["timestamp"] = format_timestamp
templates.env.filters["markdown"] = render_markdown


def get_connection(request: Request) -> Generator[psycopg.Connection[Any]]:
    """Open a database transaction that PostgreSQL itself marks read-only."""
    dsn = request.app.state.dsn or db.dsn_from_env()
    with db.connect(dsn) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        yield conn


Connection = Annotated[psycopg.Connection[Any], Depends(get_connection)]


def get_write_connection(request: Request) -> Generator[psycopg.Connection[Any]]:
    """Open the short transaction used by an admin mutation."""
    dsn = request.app.state.dsn or db.dsn_from_env()
    with db.connect(dsn) as conn:
        yield conn


WriteConnection = Annotated[psycopg.Connection[Any], Depends(get_write_connection)]


def _is_loopback_hostname(hostname: str | None) -> bool:
    if not hostname:
        return False
    if hostname.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def require_loopback(request: Request, *, check_origin: bool) -> None:
    """Enforce the localhost trust boundary for sensitive admin requests."""
    host = urlsplit(f"//{request.headers.get('host', '')}").hostname
    if not _is_loopback_hostname(host):
        raise HTTPException(status_code=403, detail="Admin requests require a loopback Host")

    origin = request.headers.get("origin")
    if check_origin and origin and not _is_loopback_hostname(urlsplit(origin).hostname):
        raise HTTPException(status_code=403, detail="Admin writes require a loopback Origin")


async def _form_field(request: Request, name: str) -> str:
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "application/x-www-form-urlencoded":
        raise HTTPException(status_code=415, detail="Expected a URL-encoded form")
    values = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    return values.get(name, [""])[0]


async def _stream_process(command: list[str]):
    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    assert process.stdout is not None
    try:
        while line := await process.stdout.readline():
            yield line.decode("utf-8", errors="replace").rstrip("\r\n")
        await process.wait()
    finally:
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=1)
            except TimeoutError:
                process.kill()
                await process.wait()


async def stream_worker_logs():
    """Follow the daemon journal, falling back to the configured local log."""
    journalctl = shutil.which("journalctl")
    if journalctl:
        yielded = False
        invocation_id = worker_service_invocation_id()
        if invocation_id:
            yield "event: notice\ndata: showing the current worker run only\n\n"
            history_command = [
                journalctl,
                "--user",
                "-n",
                "50",
                "-o",
                "cat",
                f"_SYSTEMD_INVOCATION_ID={invocation_id}",
            ]
            async for line in _stream_process(history_command):
                yielded = True
                yield f"data: {line}\n\n"

        yield "event: notice\ndata: following worker activity across restarts\n\n"
        follow_command = [
            journalctl,
            "--user",
            "-u",
            UNIT_NAME,
            "-f",
            "-n",
            "0",
            "-o",
            "cat",
        ]
        async for line in _stream_process(follow_command):
            yielded = True
            yield f"data: {line}\n\n"
        if yielded:
            return

    log_path = Path(
        os.environ.get(
            "VIDEO_LIBRARY_WORKER_LOG",
            Path.home() / ".local" / "state" / "video-library" / "worker.log",
        )
    )
    yield "event: notice\ndata: journald unavailable; using the worker log fallback\n\n"
    if not log_path.is_file():
        yield "event: notice\ndata: worker log fallback is not available\n\n"
        return
    tail = shutil.which("tail")
    if tail is None:
        yield "event: notice\ndata: log tail command is not available\n\n"
        return
    async for line in _stream_process([tail, "-F", "-n", "50", str(log_path)]):
        yield f"data: {line}\n\n"


def create_app(dsn: str | None = None) -> FastAPI:
    app = FastAPI(title="Video Library", version="1.0.0")
    app.state.dsn = dsn
    app.mount("/static", StaticFiles(directory=WEB_ROOT / "static"), name="static")

    @app.get("/api/stats")
    def api_stats(conn: Connection) -> dict[str, int]:
        return read_library_stats(conn)

    @app.get("/api/videos")
    def api_videos(
        conn: Connection,
        q: Annotated[str | None, Query(max_length=500)] = None,
        facet: str | None = None,
        value: str | None = None,
        cursor: str | None = None,
    ) -> list[dict[str, Any]]:
        try:
            return read_videos(
                conn,
                q=q,
                facet=facet,
                value=value,
                limit=DEFAULT_LIMIT,
                cursor=cursor,
            )
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.get("/api/videos/{video_id}")
    def api_video_detail(video_id: int, conn: Connection) -> dict[str, Any]:
        video = read_video_detail(conn, video_id)
        if video is None:
            raise HTTPException(status_code=404, detail="Video not found")
        return video

    @app.get("/api/facets")
    def api_facets(conn: Connection) -> dict[str, list[dict[str, Any]]]:
        return read_facet_values(conn)

    @app.get("/", response_class=HTMLResponse)
    def library_page(
        request: Request,
        conn: Connection,
        q: Annotated[str | None, Query(max_length=500)] = None,
        facet: str | None = None,
        value: str | None = None,
        cursor: str | None = None,
    ) -> HTMLResponse:
        try:
            videos = read_videos(
                conn,
                q=q,
                facet=facet,
                value=value,
                limit=DEFAULT_LIMIT,
                cursor=cursor,
            )
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

        context = {
            "stats": read_library_stats(conn),
            "facets": read_facet_values(conn),
            "facet_names": FACETS,
            "videos": videos,
            "q": q or "",
            "active_facet": facet,
            "active_value": value,
        }
        if request.headers.get("HX-Request") == "true":
            return templates.TemplateResponse(
                request=request,
                name="_video_grid.html",
                context=context,
            )
        return templates.TemplateResponse(
            request=request,
            name="library.html",
            context=context,
        )

    @app.get("/video/{video_id}", response_class=HTMLResponse)
    def detail_page(request: Request, video_id: int, conn: Connection) -> HTMLResponse:
        video = read_video_detail(conn, video_id)
        if video is None:
            raise HTTPException(status_code=404, detail="Video not found")
        return templates.TemplateResponse(
            request=request,
            name="detail.html",
            context={"video": video},
        )

    def queue_fragment(
        request: Request,
        conn: psycopg.Connection[Any],
        *,
        message: str | None = None,
        message_is_error: bool = False,
    ) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="admin/_queue.html",
            context={
                "status": read_queue_status(conn),
                "service": worker_service_status(),
                "message": message,
                "message_is_error": message_is_error,
            },
        )

    def agents_fragment(
        request: Request,
        conn: psycopg.Connection[Any],
        *,
        message: str | None = None,
        message_is_error: bool = False,
    ) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="admin/_agents.html",
            context={
                **read_agent_settings(conn),
                "message": message,
                "message_is_error": message_is_error,
            },
        )

    def history_page_response(
        request: Request,
        conn: psycopg.Connection[Any],
        *,
        q: str = "",
        message: str | None = None,
        message_is_error: bool = False,
    ) -> HTMLResponse:
        summaries = read_ingest_history(conn, q=q or None, limit=100)
        history = [read_ingest_submission(conn, row["id"]) for row in summaries]
        return templates.TemplateResponse(
            request=request,
            name="admin/history.html",
            context={
                "history": [item for item in history if item is not None],
                "q": q,
                "message": message,
                "message_is_error": message_is_error,
            },
        )

    def sources_page_response(
        request: Request,
        conn: psycopg.Connection[Any],
        *,
        q: str = "",
        message: str | None = None,
        message_is_error: bool = False,
    ) -> HTMLResponse:
        sources = read_sources(conn, q=q or None, limit=100)
        for source in sources:
            source["sync_history"] = read_source_sync_history(conn, source["id"], limit=10)
        return templates.TemplateResponse(
            request=request,
            name="admin/sources.html",
            context={
                "sources": sources,
                "q": q,
                "message": message,
                "message_is_error": message_is_error,
            },
        )

    @app.get("/admin", response_class=HTMLResponse)
    def admin_page(request: Request, conn: Connection) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="admin/dashboard.html",
            context={
                "status": read_queue_status(conn),
                "service": worker_service_status(),
                **read_agent_settings(conn),
            },
        )

    @app.get("/admin/history", response_class=HTMLResponse)
    def admin_history(
        request: Request,
        conn: Connection,
        q: Annotated[str | None, Query(max_length=500)] = None,
    ) -> HTMLResponse:
        return history_page_response(request, conn, q=q or "")

    @app.get("/admin/sources", response_class=HTMLResponse)
    def admin_sources(
        request: Request,
        conn: Connection,
        q: Annotated[str | None, Query(max_length=500)] = None,
    ) -> HTMLResponse:
        return sources_page_response(request, conn, q=q or "")

    @app.get("/admin/queue", response_class=HTMLResponse)
    def admin_queue(request: Request, conn: Connection) -> HTMLResponse:
        return queue_fragment(request, conn)

    @app.get("/admin/agents", response_class=HTMLResponse)
    def admin_agents(request: Request, conn: Connection) -> HTMLResponse:
        return agents_fragment(request, conn)

    @app.get("/admin/metrics")
    def admin_metrics(conn: Connection) -> dict[str, Any]:
        return read_queue_metrics(conn)

    @app.get("/admin/logs")
    def admin_logs(request: Request) -> StreamingResponse:
        require_loopback(request, check_origin=False)
        return StreamingResponse(
            stream_worker_logs(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/admin/ingest", response_class=HTMLResponse)
    async def admin_ingest(request: Request, conn: WriteConnection) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        refs = await _form_field(request, "refs")
        try:
            video_refs, playlist_refs = partition_ingest_refs(refs.splitlines())
        except ValueError as error:
            return queue_fragment(
                request,
                conn,
                message=str(error),
                message_is_error=True,
            )
        storage = Storage(conn)
        messages: list[str] = []
        if video_refs:
            report = ingest_refs(storage, video_refs)
            messages.append(
                f"Ingested {report.seen}: {report.new} new, "
                f"{report.already_present} already present."
            )
        if playlist_refs:
            queued = sum(
                queue_source_sync(storage, playlist_ref)[1]
                for playlist_ref in dict.fromkeys(playlist_refs)
            )
            already_queued = len(set(playlist_refs)) - queued
            messages.append(
                f"Queued {queued} source sync"
                f"{f'; {already_queued} already queued' if already_queued else ''}."
            )
        if not messages:
            return queue_fragment(
                request,
                conn,
                message="Paste at least one YouTube video, playlist, or channel URL/ID.",
                message_is_error=True,
            )
        message = " ".join(messages)
        return queue_fragment(request, conn, message=message)

    @app.post("/admin/agents/select", response_class=HTMLResponse)
    async def admin_agents_select(request: Request, conn: WriteConnection) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        agent = await _form_field(request, "agent")
        model = await _form_field(request, "model")
        reasoning_effort = await _form_field(request, "reasoning_effort")
        timeout = await _form_field(request, "timeout")
        spec = discover_agents().get(agent)
        if spec is None:
            return agents_fragment(request, conn, message="Selected agent is not available.", message_is_error=True)
        if model not in spec.models:
            return agents_fragment(request, conn, message="Selected model is not available for this agent.", message_is_error=True)
        if reasoning_effort not in spec.reasoning_efforts:
            return agents_fragment(request, conn, message="Selected reasoning effort is not available for this agent.", message_is_error=True)
        if timeout.isdigit() and 10 <= int(timeout) <= 7200:
            Storage(conn).set_agent_selection(
                agent=agent, model=model, reasoning_effort=reasoning_effort, timeout=timeout
            )
        else:
            Storage(conn).set_agent_selection(
                agent=agent, model=model, reasoning_effort=reasoning_effort
            )
        conn.commit()
        return agents_fragment(request, conn, message="Saved. Restart the worker to apply.")

    @app.post(
        "/admin/history/{submission_id}/videos/{video_id}/rerun",
        response_class=HTMLResponse,
    )
    def admin_history_rerun_video(
        request: Request,
        submission_id: int,
        video_id: int,
        conn: WriteConnection,
    ) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        detail = read_ingest_submission(conn, submission_id)
        if detail is None or not any(item["video_id"] == video_id for item in detail["items"]):
            raise HTTPException(status_code=404, detail="History video target not found")
        result = rerun_video(
            Storage(conn), video_id, rerun_of_submission_id=submission_id
        )
        return history_page_response(
            request,
            conn,
            message=f"Video rerun: {result.status.replace('_', ' ')}.",
        )

    @app.post(
        "/admin/history/{submission_id}/sources/{source_id}/rerun",
        response_class=HTMLResponse,
    )
    def admin_history_rerun_source(
        request: Request,
        submission_id: int,
        source_id: int,
        conn: WriteConnection,
    ) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        detail = read_ingest_submission(conn, submission_id)
        if detail is None or not any(
            item["playlist_id"] == source_id for item in detail["items"]
        ):
            raise HTTPException(status_code=404, detail="History source target not found")
        result = rerun_source(
            Storage(conn), source_id, rerun_of_submission_id=submission_id
        )
        return history_page_response(
            request,
            conn,
            message=f"Source rerun: {result.status.replace('_', ' ')}.",
        )

    @app.post("/admin/sources/{source_id}/sync", response_class=HTMLResponse)
    def admin_source_sync_now(
        request: Request, source_id: int, conn: WriteConnection
    ) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        try:
            result = rerun_source(Storage(conn), source_id)
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return sources_page_response(
            request,
            conn,
            message=f"Sync request: {result.status.replace('_', ' ')}.",
        )

    @app.post("/admin/videos/{video_id}/reenrich", response_class=HTMLResponse)
    def admin_reenrich(
        request: Request, video_id: int, conn: WriteConnection
    ) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        queued = enqueue_reenrich(Storage(conn), video_id)
        message = "Enrichment queued." if queued else "No new enrichment job was queued."
        return queue_fragment(request, conn, message=message)

    @app.post("/admin/metadata/backfill", response_class=HTMLResponse)
    def admin_metadata_backfill(request: Request, conn: WriteConnection) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        count = enqueue_metadata_backfill(Storage(conn))
        return queue_fragment(request, conn, message=f"Queued {count} metadata jobs.")

    @app.post("/admin/queue/reset", response_class=HTMLResponse)
    async def admin_queue_reset(request: Request, conn: WriteConnection) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        queue = await _form_field(request, "queue")
        try:
            count = Storage(conn).mark_queue_due(queue)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return queue_fragment(request, conn, message=f"Moved {count} {queue} jobs to due.")

    @app.post("/admin/worker/{action}", response_class=HTMLResponse)
    def admin_worker_action(request: Request, action: str, conn: Connection) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        if action not in {"start", "restart", "stop"}:
            raise HTTPException(status_code=404, detail="Unknown worker action")
        dsn = request.app.state.dsn or db.dsn_from_env()
        try:
            message = control_worker_service(action, dsn=dsn)
        except WorkerServiceError as error:
            message = f"Worker action failed: {error}"
        return queue_fragment(request, conn, message=message)

    @app.post("/admin/workers/prune", response_class=HTMLResponse)
    def admin_prune_workers(request: Request, conn: WriteConnection) -> HTMLResponse:
        require_loopback(request, check_origin=True)
        count = Storage(conn).delete_stale_heartbeats(
            older_than=timedelta(
                seconds=read_queue_status(conn)["heartbeat_stale_seconds"]
            )
        )
        return queue_fragment(request, conn, message=f"Removed {count} stale worker records.")

    return app


app = create_app()
