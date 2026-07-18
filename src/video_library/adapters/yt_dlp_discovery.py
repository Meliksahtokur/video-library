"""Public playlist discovery through metadata-only ``yt-dlp --flat-playlist``."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from video_library.adapters.errors import classify
from video_library.adapters.yt_dlp import find_executable
from video_library.models import DiscoveredVideo, DiscoveryPage, ErrorClass
from video_library.protocols import DiscoveryError

DEFAULT_TIMEOUT_SECONDS = 300


def source_url(source_ref: str) -> str:
    """Map the normalized source identity onto the public URL yt-dlp can scan."""
    if source_ref.startswith("@"):
        return f"https://www.youtube.com/{source_ref}/videos"
    return f"https://www.youtube.com/playlist?list={source_ref}"


def build_command(executable: Path, playlist_ref: str) -> list[str]:
    return [
        str(executable),
        "--ignore-config",
        "--flat-playlist",
        "--skip-download",
        "--dump-single-json",
        "--no-progress",
        "--no-warnings",
        "--retries",
        "0",
        "--extractor-retries",
        "0",
        source_url(playlist_ref),
    ]


def _optional_text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _published_at(entry: dict[str, Any]) -> datetime | None:
    timestamp = entry.get("timestamp")
    if isinstance(timestamp, (int, float)):
        return datetime.fromtimestamp(timestamp, tz=UTC)
    upload_date = entry.get("upload_date")
    if isinstance(upload_date, str) and len(upload_date) == 8 and upload_date.isdigit():
        return datetime.strptime(upload_date, "%Y%m%d").replace(tzinfo=UTC)
    return None


def parse_playlist(payload: str) -> DiscoveryPage:
    try:
        document = json.loads(payload)
    except json.JSONDecodeError as error:
        raise DiscoveryError("yt_dlp_discovery", ErrorClass.PARSE_CHANGED) from error

    entries = document.get("entries") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise DiscoveryError("yt_dlp_discovery", ErrorClass.PARSE_CHANGED)

    videos: list[DiscoveredVideo] = []
    for fallback_position, raw_entry in enumerate(entries):
        if not isinstance(raw_entry, dict):
            continue
        video_id = raw_entry.get("id")
        if not isinstance(video_id, str) or len(video_id) != 11:
            raise DiscoveryError("yt_dlp_discovery", ErrorClass.PARSE_CHANGED)
        duration = raw_entry.get("duration")
        position = raw_entry.get("playlist_index")
        videos.append(
            DiscoveredVideo(
                youtube_video_id=video_id,
                title=_optional_text(raw_entry.get("title")),
                channel_id=_optional_text(raw_entry.get("channel_id")),
                channel_title=_optional_text(raw_entry.get("channel"))
                or _optional_text(raw_entry.get("uploader")),
                published_at=_published_at(raw_entry),
                duration_ms=(
                    round(duration * 1000) if isinstance(duration, (int, float)) else None
                ),
                position=position if isinstance(position, int) else fallback_position,
            )
        )
    return DiscoveryPage(videos=videos, cursor=None)


class YtDlpDiscoveryProvider:
    """Enumerate a public playlist without fetching captions or media."""

    name = "yt_dlp_discovery"

    def __init__(
        self,
        executable: str | Path | None = None,
        *,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._executable = find_executable(executable)
        self._timeout = timeout_seconds

    def list_playlist(self, playlist_ref: str, cursor: str | None = None) -> DiscoveryPage:
        if cursor is not None:
            raise ValueError("yt-dlp discovery returns a complete playlist in one page")
        try:
            completed = subprocess.run(
                build_command(self._executable, playlist_ref),
                capture_output=True,
                text=True,
                timeout=self._timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise DiscoveryError("yt_dlp_discovery", ErrorClass.NETWORK) from error
        if completed.returncode != 0:
            raise DiscoveryError(
                "yt_dlp_discovery", classify(f"{completed.stdout}\n{completed.stderr}")
            )
        return parse_playlist(completed.stdout)
