"""The subtitle-only `yt-dlp` adapter — the fallback provider (ADR-0002).

A subprocess rather than the Python API: process isolation, a real timeout, and a
version we can pin and record. The cost is parsing temp output, which is cheaper
than coupling our domain model to yt-dlp's info dict.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from video_library.adapters.errors import classify, diagnostic_for
from video_library.adapters.vtt import parse_vtt
from video_library.models import ErrorClass, TranscriptResult, TranscriptStatus

PROVIDER = "yt_dlp"
DEFAULT_TIMEOUT_SECONDS = 90

# Checked for after every run. Subtitle-only is a product promise (FR-013), so we
# verify it rather than trusting a flag.
MEDIA_SUFFIXES = {
    ".mp4", ".mkv", ".webm", ".m4a", ".mp3", ".opus", ".aac", ".flv", ".wav", ".ogg",
}


class MediaFileCreated(RuntimeError):
    """yt-dlp wrote media despite --skip-download. The subtitle-only promise broke."""


def find_executable(explicit: str | Path | None = None) -> Path:
    """Locate yt-dlp: an explicit path, then $VIDEO_LIBRARY_YT_DLP, then PATH,
    then next to the running interpreter.

    The last one matters: `uv pip install` puts yt-dlp in the venv's bin, which is
    not on PATH unless the venv is activated. Cron will not have activated it.
    """
    if explicit is not None:
        return Path(explicit)

    configured = os.environ.get("VIDEO_LIBRARY_YT_DLP")
    if configured:
        return Path(configured)

    found = shutil.which("yt-dlp")
    if found is not None:
        return Path(found)

    alongside = Path(sys.executable).parent / "yt-dlp"
    if alongside.exists():
        return alongside

    raise FileNotFoundError(
        "yt-dlp not found on PATH, next to the interpreter, or in "
        "$VIDEO_LIBRARY_YT_DLP. Install it with: uv pip install yt-dlp"
    )


def provider_version(executable: Path) -> str | None:
    try:
        completed = subprocess.run(
            [str(executable), "--version"], capture_output=True, text=True, timeout=15, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return completed.stdout.strip() or None


def build_command(
    executable: Path, video_id: str, output_dir: Path, language: str
) -> list[str]:
    """One subtitle-only invocation per video.

    `--write-subs` and `--write-auto-subs` go together in a single call because
    yt-dlp already prefers a manual track over an auto one for the same language.
    Asking twice — once for manual, once for auto — is what doubled our request
    count and earned the Phase 0B block.

    `client=tv` narrows the JS-challenge surface and was measured byte-identical
    to the default client. `skip=translated_subs` keeps acquisition to original
    captions; translation belongs to the LLM stage, not the fetch.

    `--write-info-json` reports whether the written track was manual or auto and
    costs no extra HTTP request. (`--print` cannot be used for this: it suppresses
    subtitle writing.)
    """
    return [
        str(executable),
        "--ignore-config", "--no-playlist", "--no-progress", "--no-warnings",
        "--skip-download",
        # The engine owns retry and pacing. A provider retrying inside its own
        # process is traffic the circuit breaker cannot see or stop.
        "--retries", "0", "--extractor-retries", "0",
        "--extractor-args", "youtube:client=tv;skip=translated_subs",
        "--sleep-requests", "1", "--sleep-subtitles", "5",
        "--sub-langs", language, "--sub-format", "vtt",
        "--paths", str(output_dir), "--output", "subtitle.%(ext)s",
        "--write-subs", "--write-auto-subs", "--write-info-json",
        f"https://www.youtube.com/watch?v={video_id}",
    ]


def _track_is_generated(info_path: Path, language: str) -> bool | None:
    """Read manual/auto status from metadata yt-dlp already extracted."""
    try:
        info = json.loads(info_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None
    if language in (info.get("subtitles") or {}):
        return False
    if language in (info.get("automatic_captions") or {}):
        return True
    return None


def _video_duration_ms(info_path: Path) -> int | None:
    try:
        info = json.loads(info_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None
    duration = info.get("duration")
    return round(duration * 1000) if isinstance(duration, (int, float)) else None


class YtDlpSubtitleProvider:
    """Fetches captions with a single subtitle-only yt-dlp invocation."""

    name = PROVIDER

    def __init__(
        self,
        executable: str | Path | None = None,
        *,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._executable = find_executable(executable)
        self._timeout = timeout_seconds
        self._version = provider_version(self._executable)

    def fetch(self, video_id: str, preferred_languages: list[str]) -> TranscriptResult:
        language = preferred_languages[0]
        with tempfile.TemporaryDirectory(prefix="video-library-") as temporary:
            output_dir = Path(temporary)
            try:
                completed = subprocess.run(
                    build_command(self._executable, video_id, output_dir, language),
                    capture_output=True,
                    text=True,
                    timeout=self._timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return self._error(
                    TranscriptStatus.RETRYABLE_ERROR, ErrorClass.NETWORK, "yt_dlp_timeout"
                )

            files = [path for path in output_dir.rglob("*") if path.is_file()]
            if any(path.suffix.lower() in MEDIA_SUFFIXES for path in files):
                # Never downgrade this to a metadata flag. Downloading media is the
                # one thing this adapter promises not to do.
                raise MediaFileCreated(
                    f"yt-dlp wrote a media file for {video_id} despite --skip-download"
                )

            vtt_files = sorted(path for path in files if path.suffix.lower() == ".vtt")
            info_files = sorted(path for path in files if path.name.endswith(".info.json"))

            if completed.returncode != 0 or not vtt_files:
                # `classify()` already read stdout+stderr; the diagnostic it
                # chose is the only thing the worker really needs, so build it
                # here and hand the worker a reason it can read at a glance.
                # The literal "yt_dlp" that used to live in `error_summary` was
                # the same word as the provider name, which meant the `jobs`
                # table could not tell apart an HTTP 429 from a parse change
                # without re-running the call.
                upstream = f"{completed.stdout}\n{completed.stderr}"
                error_class = classify(upstream)
                if error_class in {
                    ErrorClass.BLOCKED,
                    ErrorClass.RATE_LIMITED,
                    ErrorClass.NETWORK,
                    ErrorClass.PARSE_CHANGED,
                }:
                    return self._error(
                        TranscriptStatus.RETRYABLE_ERROR,
                        error_class,
                        diagnostic_for(upstream, error_class),
                    )
                return TranscriptResult(
                    status=TranscriptStatus.NOT_FOUND,
                    provider=self.name,
                    provider_version=self._version,
                    error_class=ErrorClass.NOT_AVAILABLE,
                    error_summary=diagnostic_for(upstream, ErrorClass.NOT_AVAILABLE),
                )

            segments = parse_vtt(vtt_files[0].read_text(encoding="utf-8", errors="replace"))
            if not segments:
                return self._error(
                    TranscriptStatus.TERMINAL_ERROR, ErrorClass.PARSE_CHANGED, "empty_vtt"
                )

            info_path = info_files[0] if info_files else None
            metadata: dict[str, object] = {}
            is_generated: bool | None = None
            if info_path is not None:
                is_generated = _track_is_generated(info_path, language)
                duration_ms = _video_duration_ms(info_path)
                if duration_ms is not None:
                    metadata["video_duration_ms"] = duration_ms

            if is_generated is None:
                # We could not tell. Claiming "manual" would assert a human wrote
                # these captions, which is the more damaging thing to be wrong
                # about, so assume auto and record that it was assumed.
                is_generated = True
                metadata["is_generated_known"] = False

            return TranscriptResult(
                status=TranscriptStatus.FOUND,
                provider=self.name,
                provider_version=self._version,
                language=language,
                is_generated=is_generated,
                segments=segments,
                provider_metadata=metadata,
                retrieved_at=datetime.now(UTC),
            )

    def _error(
        self, status: TranscriptStatus, error_class: ErrorClass, diagnostic: str
    ) -> TranscriptResult:
        return TranscriptResult(
            status=status,
            provider=self.name,
            provider_version=self._version,
            error_class=error_class,
            error_summary=diagnostic,
        )
