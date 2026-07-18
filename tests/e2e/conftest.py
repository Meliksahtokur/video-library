"""Isolated live server and committed PostgreSQL state for browser tests."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Generator

import httpx
import pytest

from video_library import db
from video_library.models import DiscoveredVideo
from video_library.storage import Storage


def _unused_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def _seed_admin_tables(dsn: str) -> None:
    with db.connect(dsn) as conn:
        db.reset(conn)
        db.migrate(conn)
        storage = Storage(conn)
        for index in range(12):
            video_id, created = storage.upsert_video(
                DiscoveredVideo(youtube_video_id=f"e2e_video_{index:02d}")
            )
            assert created
            for job_type in ("fetch_transcript", "fetch_metadata", "enrich_video"):
                assert storage.enqueue(
                    job_type=job_type,
                    subject_type="video",
                    subject_id=video_id,
                    input_hash=f"e2e-{job_type}-{index}",
                )
        conn.commit()


@pytest.fixture(scope="module")
def e2e_base_url(migrated_dsn: str) -> Generator[str]:
    """Run the real ASGI app on an ephemeral port against the disposable test DB."""
    _seed_admin_tables(migrated_dsn)
    port = _unused_port()
    base_url = f"http://127.0.0.1:{port}"
    environment = os.environ.copy()
    environment["VIDEO_LIBRARY_DSN"] = migrated_dsn
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "video_library.web:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("E2E web server exited during startup")
            try:
                if httpx.get(f"{base_url}/admin", timeout=0.5).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.05)
        else:
            raise RuntimeError("E2E web server did not become ready")
        yield base_url
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        with db.connect(migrated_dsn) as conn:
            db.reset(conn)
            db.migrate(conn)
            conn.commit()
