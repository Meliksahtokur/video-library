"""Metadata-only public playlist discovery adapter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from video_library.adapters.yt_dlp_discovery import (
    build_command,
    parse_playlist,
    source_url,
)
from video_library.models import ErrorClass
from video_library.protocols import DiscoveryError


def test_discovery_command_is_flat_and_never_downloads_media() -> None:
    command = build_command(Path("/usr/bin/yt-dlp"), "PLaVnBFBK4PI4")
    assert "--flat-playlist" in command
    assert "--skip-download" in command
    assert "--dump-single-json" in command
    assert "--retries" in command and command[command.index("--retries") + 1] == "0"


def test_channel_handle_uses_its_public_videos_url() -> None:
    assert source_url("@video_library") == "https://www.youtube.com/@video_library/videos"


def test_playlist_json_becomes_discovered_videos() -> None:
    page = parse_playlist(
        json.dumps(
            {
                "entries": [
                    {
                        "id": "aaaaaaaaaaa",
                        "title": "First",
                        "channel_id": "UC123",
                        "channel": "Publisher",
                        "duration": 12.5,
                        "timestamp": 1_700_000_000,
                        "playlist_index": 1,
                    },
                    {"id": "bbbbbbbbbbb", "title": "Second"},
                ]
            }
        )
    )
    assert [video.youtube_video_id for video in page.videos] == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert page.videos[0].duration_ms == 12_500
    assert page.videos[0].channel_title == "Publisher"
    assert page.cursor is None


def test_playlist_json_shape_changes_fail_explicitly() -> None:
    with pytest.raises(DiscoveryError) as caught:
        parse_playlist('{"unexpected": []}')
    assert caught.value.error_class is ErrorClass.PARSE_CHANGED
