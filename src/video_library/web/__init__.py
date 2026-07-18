"""Local, read-only HTTP facade for the video library."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Annotated, Any

import markdown as markdown_lib
import psycopg
from markupsafe import Markup
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from video_library import db
from video_library.reads import DEFAULT_LIMIT, FACETS
from video_library.reads import facet_values as read_facet_values
from video_library.reads import get_video_detail as read_video_detail
from video_library.reads import library_stats as read_library_stats
from video_library.reads import list_videos as read_videos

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

    return app


app = create_app()
