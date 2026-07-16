"""Reproducible Phase 0B transcript-provider measurement harness.

The raw result is local-only because it can contain video IDs and bounded
provider metadata. ``render_report`` emits the public, identifier-free report.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Iterable


PROVIDERS = ("youtube_transcript_api", "yt_dlp")

# Pacing is jittered rather than fixed: a constant interval is a machine
# signature. The mean is kept at the user-selected 6 seconds.
PACING_MIN_SECONDS = 4.0
PACING_MAX_SECONDS = 8.0

# Statuses that mean the adapter was never allowed to run. They must never be
# counted as attempted; conflating them reports an untouched job as measured.
NOT_ATTEMPTED_STATUSES = {"not_run", "deferred"}
FINAL_STATUSES = {"found", "not_found", "terminal_error"}

# A transcript whose last timestamp covers only a fraction of the video is
# silently truncated rather than absent. Pattern adapted from steipete/summarize
# (MIT); coverage is measured against video duration instead of character count
# because auto-caption formats duplicate text and inflate character counts.
COVERAGE_FLAG_RATIO = 0.5

MEDIA_SUFFIXES = {
    ".3gp", ".aac", ".avi", ".flac", ".m4a", ".mkv", ".mov", ".mp3",
    ".mp4", ".mpeg", ".ogg", ".opus", ".wav", ".webm",
}
VTT_TIMESTAMP = re.compile(
    r"^(?P<start>(?:\d{2,}:)?\d{2}:\d{2}[.,]\d{3})\s+-->\s+"
    r"(?P<end>(?:\d{2,}:)?\d{2}:\d{2}[.,]\d{3})"
)
VTT_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Segment:
    start_ms: int
    duration_ms: int
    text: str


@dataclass
class AttemptResult:
    status: str
    error_class: str | None = None
    language: str | None = None
    is_generated: bool | None = None
    segments: list[Segment] | None = None
    diagnostic: str | None = None
    media_created: bool = False


@dataclass
class ScheduledJob:
    provider: str
    video_id: str
    sequence: int
    title: str
    channel: str
    duration_ms: int | None = None
    due_at: float = 0.0
    attempts: list[dict[str, Any]] = field(default_factory=list)
    elapsed_ms: int = 0
    final: AttemptResult | None = None


@dataclass
class ProviderCircuit:
    """Open means: stop calling this provider for the rest of the run.

    The engine never sleeps out a block in-process. A blocked provider defers
    its remaining jobs with a ``retry_at`` and the run exits, so the operator
    (or a later resume) decides when to try again.
    """

    open: bool = False
    blocked_error_class: str | None = None
    blocked_at_sequence: int | None = None


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def duration_ms(timestamp: str) -> int:
    """Convert a WebVTT timestamp to milliseconds."""
    fields = timestamp.replace(",", ".").split(":")
    if len(fields) == 2:
        hours, minutes, seconds = 0, int(fields[0]), float(fields[1])
    else:
        hours, minutes, seconds = int(fields[0]), int(fields[1]), float(fields[2])
    return int((hours * 3600 + minutes * 60 + seconds) * 1000)


def parse_vtt(text: str) -> list[Segment]:
    """Parse VTT cues while retaining only measurement segments."""
    segments: list[Segment] = []
    lines = iter(text.replace("\ufeff", "").splitlines())
    for line in lines:
        match = VTT_TIMESTAMP.match(line.strip())
        if not match:
            continue
        cue_lines: list[str] = []
        for cue_line in lines:
            if not cue_line.strip():
                break
            cue_lines.append(cue_line.strip())
        start = duration_ms(match.group("start"))
        end = duration_ms(match.group("end"))
        cue_text = VTT_TAG.sub("", " ".join(cue_lines)).strip()
        segments.append(Segment(start, max(0, end - start), cue_text))
    return segments


def normalize_error(message: str) -> str:
    """Map upstream error text to a stable, identifier-free error class."""
    value = message.lower()
    if any(token in value for token in ("429", "too many requests", "rate limit")):
        return "rate_limited"
    if any(token in value for token in (
        "requestblocked", "ipblocked", "sign in to confirm", "not a bot", "captcha",
        "access denied", "po token", "potoken",
    )):
        return "blocked"
    if any(token in value for token in (
        "no transcript", "transcripts are disabled", "subtitles are not available",
        "no subtitles", "video unavailable", "private video", "age restricted",
    )):
        return "not_available"
    if any(token in value for token in (
        "unable to extract", "unparsable", "unsupported url", "extractor error",
    )):
        return "parse_changed"
    if any(token in value for token in (
        "timeout", "timed out", "connection", "temporary failure", "network",
        "name resolution", "ssl",
    )):
        return "network"
    return "unknown"


def parse_duration_label(label: str | None) -> int | None:
    """Convert a fixture duration label such as ``30:29`` to milliseconds."""
    if not label:
        return None
    try:
        parts = [int(part) for part in str(label).strip().split(":")]
    except ValueError:
        return None
    if not 1 <= len(parts) <= 3:
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds * 1000


def coverage_ratio(segments: list[Segment], video_duration_ms: int | None) -> float | None:
    """How much of the video the transcript's last timestamp actually reaches.

    Guards against a provider returning a well-formed but truncated transcript,
    which otherwise looks like success.
    """
    if not segments or not video_duration_ms:
        return None
    last_end_ms = segments[-1].start_ms + segments[-1].duration_ms
    return last_end_ms / video_duration_ms


def transcript_metrics(
    segments: Iterable[Segment], video_duration_ms: int | None = None
) -> dict[str, Any]:
    items = list(segments)
    normalized = "\n".join(" ".join(item.text.split()) for item in items if item.text.strip())
    empty_count = sum(not item.text.strip() for item in items)
    reverse_count = sum(
        later.start_ms < earlier.start_ms for earlier, later in zip(items, items[1:])
    )
    coverage = coverage_ratio(items, video_duration_ms)
    return {
        "segment_count": len(items),
        "first_start_ms": items[0].start_ms if items else None,
        "last_end_ms": (items[-1].start_ms + items[-1].duration_ms) if items else None,
        "empty_segment_count": empty_count,
        "reverse_timestamp_count": reverse_count,
        "non_empty_segment_ratio": (len(items) - empty_count) / len(items) if items else 0,
        "transcript_sha256": hashlib.sha256(normalized.encode()).hexdigest() if normalized else None,
        "character_count": len(normalized),
        "coverage_ratio": round(coverage, 4) if coverage is not None else None,
        "truncated_suspected": coverage is not None and coverage < COVERAGE_FLAG_RATIO,
    }


def build_youtube_transcript_api() -> Any:
    """Create one API object per batch.

    A fresh instance per video means a fresh ``requests.Session``, which throws
    away guest-session and cookie continuity and makes the caller look like a
    new anonymous client on every request.
    """
    from youtube_transcript_api import YouTubeTranscriptApi

    return YouTubeTranscriptApi()


def fetch_youtube_transcript_api(
    video_id: str, languages: list[str], api: Any
) -> AttemptResult:
    from youtube_transcript_api import _errors as errors

    try:
        transcript_list = api.list(video_id)
        selected = transcript_list.find_transcript(languages)
        fetched = selected.fetch()
        segments = [
            Segment(
                start_ms=round(item.start * 1000),
                duration_ms=round(item.duration * 1000),
                text=item.text,
            )
            for item in fetched
        ]
        return AttemptResult(
            status="found",
            language=selected.language_code,
            is_generated=selected.is_generated,
            segments=segments,
        )
    except (errors.NoTranscriptFound, errors.TranscriptsDisabled, errors.VideoUnavailable,
            errors.AgeRestricted, errors.VideoUnplayable) as exc:
        return AttemptResult("not_found", "not_available", diagnostic=type(exc).__name__)
    except (errors.RequestBlocked, errors.IpBlocked, errors.PoTokenRequired) as exc:
        return AttemptResult("retryable_error", "blocked", diagnostic=type(exc).__name__)
    except errors.YouTubeDataUnparsable as exc:
        return AttemptResult("retryable_error", "parse_changed", diagnostic=type(exc).__name__)
    except errors.YouTubeRequestFailed as exc:
        return AttemptResult("retryable_error", normalize_error(str(exc)), diagnostic=type(exc).__name__)
    except errors.YouTubeTranscriptApiException as exc:
        return AttemptResult("terminal_error", normalize_error(str(exc)), diagnostic=type(exc).__name__)
    except OSError as exc:
        return AttemptResult("retryable_error", "network", diagnostic=type(exc).__name__)
    except Exception as exc:  # Classify newly introduced upstream exceptions too.
        return AttemptResult("terminal_error", normalize_error(str(exc)), diagnostic=type(exc).__name__)


def _yt_dlp_command(
    executable: Path, video_id: str, output_dir: Path, language: str,
) -> list[str]:
    """One subtitle-only invocation per video.

    ``--write-subs`` and ``--write-auto-subs`` are requested together because
    yt-dlp already prefers a manual track over an auto one for the same
    language. Asking twice doubled the request count for no extra data.

    ``client=tv`` narrows the JS-challenge surface and was measured to return
    output identical to the default client. ``skip=translated_subs`` keeps
    acquisition to original captions; translation belongs to the LLM stage.
    ``--write-info-json`` reports whether the written track was manual or auto
    and costs no additional HTTP request.
    """
    return [
        str(executable), "--ignore-config", "--no-playlist", "--no-progress", "--no-warnings",
        "--skip-download", "--retries", "0", "--extractor-retries", "0",
        "--extractor-args", "youtube:client=tv;skip=translated_subs",
        "--sleep-requests", "1", "--sleep-subtitles", "5",
        "--sub-langs", language, "--sub-format", "vtt", "--paths", str(output_dir),
        "--output", "subtitle.%(ext)s",
        "--write-subs", "--write-auto-subs", "--write-info-json",
        f"https://www.youtube.com/watch?v={video_id}",
    ]


def _track_is_generated(info_path: Path, language: str) -> bool | None:
    """Read manual/auto track availability from the already-extracted metadata."""
    try:
        info = json.loads(info_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None
    if language in (info.get("subtitles") or {}):
        return False
    if language in (info.get("automatic_captions") or {}):
        return True
    return None


def fetch_yt_dlp(video_id: str, languages: list[str], executable: Path) -> AttemptResult:
    """Fetch captions with a single subtitle-only yt-dlp invocation.

    The temporary directory is inspected for any accidentally created media
    file before it is removed.
    """
    language = languages[0]
    with tempfile.TemporaryDirectory(prefix="video-library-spike-") as temporary:
        output_dir = Path(temporary)
        try:
            completed = subprocess.run(
                _yt_dlp_command(executable, video_id, output_dir, language),
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return AttemptResult("retryable_error", "network", diagnostic="yt_dlp_timeout")
        all_files = [path for path in output_dir.rglob("*") if path.is_file()]
        media_created = any(path.suffix.lower() in MEDIA_SUFFIXES for path in all_files)
        vtt_files = sorted(path for path in all_files if path.suffix.lower() == ".vtt")
        info_files = sorted(path for path in all_files if path.name.endswith(".info.json"))
        if completed.returncode == 0 and vtt_files:
            segments = parse_vtt(vtt_files[0].read_text(encoding="utf-8", errors="replace"))
            if not segments:
                return AttemptResult(
                    "terminal_error", "parse_changed", diagnostic="empty_vtt",
                    media_created=media_created,
                )
            return AttemptResult(
                "found", language=language,
                is_generated=_track_is_generated(info_files[0], language) if info_files else None,
                segments=segments, media_created=media_created,
            )
        error_class = normalize_error(f"{completed.stdout}\n{completed.stderr}")
        if error_class in {"blocked", "rate_limited", "network", "parse_changed"}:
            return AttemptResult("retryable_error", error_class, media_created=media_created)
        return AttemptResult("not_found", "not_available", media_created=media_created)


def package_version(distribution: str) -> str:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def percentile(values: list[float], proportion: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((len(ordered) - 1) * proportion)))
    return ordered[index]


def progress_bar(completed: int, total: int, width: int = 20) -> str:
    filled = round(width * completed / total) if total else 0
    return f"[{'#' * filled}{'.' * (width - filled)}] {completed}/{total} ({completed / total * 100:5.1f}%)"


def local_video_label(job: ScheduledJob) -> str:
    return f"{job.channel} — {job.title}".strip(" —")


def terminal_status(result: AttemptResult) -> str:
    if result.status == "found":
        return "OK"
    if result.status == "not_found":
        return "MISS"
    if result.status == "deferred":
        return "DEFER"
    return "ERROR"


def run_scheduler(
    videos: list[dict[str, Any]],
    languages: list[str],
    fetchers: dict[str, Callable[[str, list[str]], AttemptResult]],
    *,
    pacing_min_seconds: float = PACING_MIN_SECONDS,
    pacing_max_seconds: float = PACING_MAX_SECONDS,
    max_retries: int = 2,
    retry_after_seconds: int = 3600,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    jitter: Callable[[float, float], float] = random.uniform,
    reporter: Callable[[str], None] | None = None,
    checkpoint: Callable[[dict[str, Any]], None] | None = None,
    completed: set[tuple[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Run provider-aware, deferrable spike jobs with one worker.

    ``yt-dlp`` is a single-video adapter only. The engine owns pacing and retry
    so both providers share one policy.

    A block never becomes an in-process sleep. When a provider returns
    ``blocked``/``rate_limited`` its circuit opens for the remainder of the run
    and its untouched jobs are recorded as ``deferred`` with a ``retry_at``,
    carrying ``attempt_count == 0`` so they can never be mistaken for measured
    work. The operator decides when to resume.
    """
    providers = list(fetchers)
    circuits = {provider: ProviderCircuit() for provider in providers}
    already_done = completed or set()
    jobs = [
        ScheduledJob(
            provider, video["youtube_video_id"], sequence,
            title=video.get("title", "Untitled"),
            channel=video.get("channel", "Unknown channel"),
            duration_ms=parse_duration_label(video.get("duration")),
        )
        for sequence, video in enumerate(videos)
        for provider in providers
        if (provider, video["youtube_video_id"]) not in already_done
    ]
    pending = list(jobs)
    finished: list[ScheduledJob] = []
    last_started: float | None = None

    def row_for(job: ScheduledJob) -> dict[str, Any]:
        assert job.final is not None
        row: dict[str, Any] = {
            "video_id": job.video_id, "provider": job.provider, "status": job.final.status,
            "error_class": job.final.error_class, "attempt_count": len(job.attempts),
            "duration_ms": job.elapsed_ms, "attempts": job.attempts,
            "language": job.final.language, "is_generated": job.final.is_generated,
            "media_created": job.final.media_created,
        }
        if job.final.status == "found" and job.final.segments is not None:
            row.update(transcript_metrics(job.final.segments, job.duration_ms))
        if job.final.status == "deferred":
            row["retry_at"] = job.due_at
        return row

    def finish(job: ScheduledJob) -> None:
        assert job.final is not None
        pending.remove(job)
        finished.append(job)
        if checkpoint:
            checkpoint(row_for(job))
        if reporter:
            reporter(
                f"{progress_bar(len(finished), len(jobs))} [{job.provider}] "
                f"{terminal_status(job.final):5} {local_video_label(job)} "
                f"({job.elapsed_ms / 1000:.2f}s)"
            )

    def defer_provider(provider: str, error_class: str) -> None:
        """Record every untouched job of a blocked provider without calling it."""
        for other in list(pending):
            if other.provider != provider:
                continue
            other.final = AttemptResult("deferred", error_class, diagnostic="provider_circuit_open")
            other.due_at = time.time() + retry_after_seconds
            finish(other)

    while pending:
        now = monotonic()
        runnable = [job for job in pending if not circuits[job.provider].open]
        if not runnable:
            break
        eligible = [job for job in runnable if job.due_at <= now]
        if not eligible:
            # Only bounded transient backoff can land here; a block never waits.
            sleep(max(0.0, min(job.due_at for job in runnable) - now))
            continue
        job = min(eligible, key=lambda item: (item.due_at, item.sequence))
        if last_started is not None:
            pace = jitter(pacing_min_seconds, pacing_max_seconds)
            elapsed = monotonic() - last_started
            if elapsed < pace:
                sleep(pace - elapsed)
        started = monotonic()
        last_started = started
        result = fetchers[job.provider](job.video_id, languages)
        attempt_ms = round((monotonic() - started) * 1000)
        job.elapsed_ms += attempt_ms
        job.attempts.append({
            "number": len(job.attempts) + 1,
            "duration_ms": attempt_ms,
            "status": result.status,
            "error_class": result.error_class,
            "diagnostic": result.diagnostic,
        })

        if result.status in FINAL_STATUSES:
            job.final = result
            finish(job)
            continue

        if result.error_class in {"blocked", "rate_limited"}:
            circuits[job.provider].open = True
            circuits[job.provider].blocked_error_class = result.error_class
            circuits[job.provider].blocked_at_sequence = job.sequence
            job.final = AttemptResult("deferred", result.error_class, diagnostic=result.diagnostic)
            job.due_at = time.time() + retry_after_seconds
            finish(job)
            if reporter:
                reporter(
                    f"STOP  [{job.provider}] {result.error_class}; circuit open, "
                    f"remaining jobs deferred (no in-process wait)"
                )
            defer_provider(job.provider, result.error_class)
            continue

        if len(job.attempts) <= max_retries:
            job.due_at = monotonic() + (2 ** (len(job.attempts) - 1))
        else:
            job.final = result
            finish(job)

    # Anything still pending had an open circuit before it was ever scheduled.
    for job in list(pending):
        job.final = AttemptResult("deferred", circuits[job.provider].blocked_error_class,
                                  diagnostic="provider_circuit_open")
        job.due_at = time.time() + retry_after_seconds
        finish(job)

    provider_rows: dict[str, list[dict[str, Any]]] = {provider: [] for provider in providers}
    for job in sorted(finished, key=lambda item: item.sequence):
        provider_rows[job.provider].append(row_for(job))
    return [
        {"provider": provider, "stopped_for_block": circuits[provider].open,
         "blocked_error_class": circuits[provider].blocked_error_class,
         "rows": provider_rows[provider]}
        for provider in providers
    ]


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    # A job is attempted only if the adapter actually ran for it. Deferred and
    # not_run jobs were never called; counting them as attempted is what let an
    # earlier run display 60/60 while most jobs never touched the network.
    attempted = [
        row for row in rows
        if row["status"] not in NOT_ATTEMPTED_STATUSES or row.get("attempt_count", 0) > 0
    ]
    deferred = [row for row in rows if row["status"] == "deferred"]
    not_run = [row for row in rows if row["status"] == "not_run"]
    found = [row for row in attempted if row["status"] == "found"]
    durations = [row["duration_ms"] / 1000 for row in attempted if "duration_ms" in row]
    error_classes: dict[str, int] = {}
    languages: dict[str, int] = {}
    generated: dict[str, int] = {}
    for row in attempted:
        if row.get("error_class"):
            error_classes[row["error_class"]] = error_classes.get(row["error_class"], 0) + 1
    for row in found:
        if row.get("language"):
            languages[row["language"]] = languages.get(row["language"], 0) + 1
        kind = "generated" if row.get("is_generated") else "manual"
        generated[kind] = generated.get(kind, 0) + 1
    return {
        "fixture_count": len(rows), "attempted_count": len(attempted), "found_count": len(found),
        "deferred_count": len(deferred), "not_run_count": len(not_run),
        "completion_rate": len(attempted) / len(rows) if rows else None,
        # Preserve the frozen fixture denominator. Dropping blocked videos from
        # it would incorrectly label an incomplete run as successful.
        "success_rate": len(found) / len(rows) if rows else None,
        "median_seconds": statistics.median(durations) if durations else None,
        "p95_seconds": percentile(durations, 0.95), "error_classes": error_classes,
        "languages": languages, "track_kind": generated,
        "timestamp_integrity": {
            "reverse_timestamp_rows": sum(bool(row.get("reverse_timestamp_count")) for row in found),
            "non_empty_ratio_min": min((row.get("non_empty_segment_ratio", 0) for row in found), default=None),
            "truncated_suspected_rows": sum(bool(row.get("truncated_suspected")) for row in found),
            "coverage_ratio_min": min(
                (row["coverage_ratio"] for row in found if row.get("coverage_ratio") is not None),
                default=None,
            ),
        },
        "media_created_count": sum(bool(row.get("media_created")) for row in attempted),
    }


def render_report(result: dict[str, Any]) -> str:
    summaries = [
        {"provider": item["provider"], **aggregate(item["rows"]), "stopped_for_block": item["stopped_for_block"]}
        for item in result["providers"]
    ]
    all_by_video: dict[str, bool] = {}
    for provider in result["providers"]:
        for row in provider["rows"]:
            all_by_video[row["video_id"]] = all_by_video.get(row["video_id"], False) or row["status"] == "found"
    combined = sum(all_by_video.values()) / len(all_by_video) if all_by_video else None
    complete = all(item["attempted_count"] == item["fixture_count"] for item in summaries)
    primary_pass = complete and any((item["success_rate"] or 0) >= 0.80 for item in summaries)
    p95_pass = complete and all(
        item["p95_seconds"] is not None and item["p95_seconds"] < 20 for item in summaries
    )
    combined_pass = complete and combined is not None and combined >= 0.90
    def threshold_state(passed: bool) -> str:
        if not complete:
            return "not evaluated (run incomplete)"
        return "passed" if passed else "failed"
    lines = [
        "# Phase 0B Transcript Spike Result", "",
        f"- Run time: {result['started_at']} — {result['completed_at']}",
        f"- Fixture: {result['fixture']['fixture_version']}; {result['fixture']['video_count']} videos",
        "- Conditions: local network, no cookies/proxy, concurrency 1, subtitles only",
        "- The raw measurement is not public; this report contains no video or playlist ID and no transcript text.",
        "", "## Result summary", "",
        "| Provider | Attempted | Deferred | Found / fixture | Success | Median s | p95 s | Circuit opened | Media |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for item in summaries:
        rate = "-" if item["success_rate"] is None else f"{item['success_rate'] * 100:.1f}%"
        median = "-" if item["median_seconds"] is None else f"{item['median_seconds']:.2f}"
        p95 = "-" if item["p95_seconds"] is None else f"{item['p95_seconds']:.2f}"
        lines.append(
            f"| {item['provider']} | {item['attempted_count']} | {item['deferred_count']} | "
            f"{item['found_count']} / {item['fixture_count']} | {rate} | "
            f"{median} | {p95} | {'yes' if item['stopped_for_block'] else 'no'} | {item['media_created_count']} |"
        )
    combined_text = "-" if combined is None else f"{combined * 100:.1f}%"
    lines.extend(["", "## Frozen threshold evaluation", "",
                  f"- Combined retrieval ≥90%: **{threshold_state(combined_pass)}** ({combined_text})",
                  f"- One primary candidate ≥80%: **{threshold_state(primary_pass)}**",
                  f"- Provider p95 <20 s/video: **{threshold_state(p95_pass)}**",
                  f"- No media file created in attempted calls: **{'passed' if all(item['media_created_count'] == 0 for item in summaries) else 'failed'}**",
                  "", "## Errors and integrity", ""])
    for item in summaries:
        errors = ", ".join(f"{key}: {value}" for key, value in sorted(item["error_classes"].items())) or "none"
        languages = ", ".join(f"{key}: {value}" for key, value in sorted(item["languages"].items())) or "none"
        kind = ", ".join(f"{key}: {value}" for key, value in sorted(item["track_kind"].items())) or "none"
        integrity = item["timestamp_integrity"]
        ratio = integrity["non_empty_ratio_min"]
        coverage = integrity["coverage_ratio_min"]
        lines.extend([
            f"### {item['provider']}", "",
            f"- Error classes: {errors}", f"- Languages: {languages}", f"- Track type: {kind}",
            f"- Results with reverse timestamps: {integrity['reverse_timestamp_rows']}; minimum non-empty segment ratio: {'-' if ratio is None else f'{ratio * 100:.2f}%'}",
            f"- Truncation guard: {integrity['truncated_suspected_rows']} result(s) below "
            f"{COVERAGE_FLAG_RATIO * 100:.0f}% of video duration; minimum coverage "
            f"{'-' if coverage is None else f'{coverage * 100:.1f}%'}",
            "",
        ])
    lines.extend(["## Decision status", ""])
    if not complete:
        lines.extend([
            "An incomplete run is insufficient evidence for provider selection or the A/B/C "
            "access-policy decision. Provider order, retry budget, and unofficial-access policy "
            "remain unchanged until the user decides.",
            "",
        ])
    else:
        gates_passed = combined_pass and primary_pass and p95_pass
        lines.extend([
            f"The run is complete: every fixture job reached the adapter and none was deferred. "
            f"Frozen thresholds {'all passed' if gates_passed else 'were not all met'}.",
            "",
            "This measures retrieval only. It does not by itself decide the A/B/C access-policy "
            "question, which remains the user's explicit choice (see ADR-0002).",
            "",
        ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 0B transcript provider spike")
    parser.add_argument("--manifest", type=Path, help="Local, gitignored fixture")
    parser.add_argument("--output", type=Path, help="Gitignored local raw JSON")
    parser.add_argument("--from-result", type=Path, help="Render a report from existing local raw JSON")
    parser.add_argument("--report", type=Path, required=True, help="Identifier-free public Markdown report")
    parser.add_argument("--languages", default="en", help="Comma-separated language preference")
    parser.add_argument("--quiet", action="store_true", help="Suppress local live progress output")
    parser.add_argument("--pacing-min-seconds", type=float, default=PACING_MIN_SECONDS)
    parser.add_argument("--pacing-max-seconds", type=float, default=PACING_MAX_SECONDS)
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--retry-after-seconds", type=int, default=3600,
                        help="retry_at offset recorded for deferred jobs; never slept in-process")
    parser.add_argument("--providers", default=",".join(PROVIDERS),
                        help="Comma-separated providers to measure in this pass")
    parser.add_argument("--limit", type=int, help="Measure only the first N fixture videos (canary)")
    parser.add_argument("--checkpoint", type=Path,
                        help="Gitignored local JSONL; appended after every job so an "
                             "interrupted run keeps its evidence")
    parser.add_argument("--resume", action="store_true",
                        help="Skip jobs already final in --checkpoint")
    args = parser.parse_args()
    if args.from_result:
        if args.manifest or args.output:
            parser.error("--from-result cannot be combined with --manifest or --output")
        result = json.loads(args.from_result.read_text(encoding="utf-8"))
        args.report.write_text(render_report(result), encoding="utf-8")
        return 0
    if not args.manifest or not args.output:
        parser.error("--manifest and --output are required for a measurement run")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    videos = manifest["videos"]
    if not videos or any(not item.get("youtube_video_id") for item in videos):
        raise ValueError("Manifest must contain at least one video ID")
    if args.limit is not None:
        videos = videos[: args.limit]
    languages = [item.strip() for item in args.languages.split(",") if item.strip()]
    if not languages:
        raise ValueError("At least one language is required")
    selected = [item.strip() for item in args.providers.split(",") if item.strip()]
    unknown = set(selected) - set(PROVIDERS)
    if unknown:
        parser.error(f"Unknown provider(s): {', '.join(sorted(unknown))}")
    if args.resume and not args.checkpoint:
        parser.error("--resume requires --checkpoint")
    yt_dlp_executable = Path(sys.executable).parent / "yt-dlp"
    if "yt_dlp" in selected and not yt_dlp_executable.exists():
        raise FileNotFoundError(f"yt-dlp executable not found: {yt_dlp_executable}")
    started_at = utc_now()
    config = {"languages": languages, "providers": selected,
              "pacing_min_seconds": args.pacing_min_seconds,
              "pacing_max_seconds": args.pacing_max_seconds,
              "max_retries": args.max_retries,
              "retry_after_seconds": args.retry_after_seconds,
              "yt_dlp_extractor_args": "youtube:client=tv;skip=translated_subs",
              "cookie": False, "proxy": False, "media_download": False,
              "yt_dlp_retries": 0, "yt_dlp_extractor_retries": 0}
    result = {
        "schema_version": "transcript-spike-result-v1", "run_id": f"spike-{uuid.uuid4()}",
        "started_at": started_at,
        "environment": "local", "python_version": sys.version.split()[0],
        "fixture": {"fixture_version": manifest["fixture_version"], "video_count": len(videos)},
        "config": config,
        "config_sha256": hashlib.sha256(
            json.dumps(config, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "provider_versions": {"youtube_transcript_api": package_version("youtube-transcript-api"),
                              "yt_dlp": package_version("yt-dlp")},
        "providers": [],
    }
    api = build_youtube_transcript_api() if "youtube_transcript_api" in selected else None
    available: dict[str, Callable[[str, list[str]], AttemptResult]] = {
        "youtube_transcript_api": lambda video_id, preferred: fetch_youtube_transcript_api(
            video_id, preferred, api
        ),
        "yt_dlp": lambda video_id, preferred: fetch_yt_dlp(video_id, preferred, yt_dlp_executable),
    }
    fetchers = {provider: available[provider] for provider in selected}

    completed: set[tuple[str, str]] = set()
    if args.resume and args.checkpoint and args.checkpoint.exists():
        for line in args.checkpoint.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("status") in FINAL_STATUSES:
                completed.add((row["provider"], row["video_id"]))
    checkpoint_sink: Callable[[dict[str, Any]], None] | None = None
    if args.checkpoint:
        checkpoint_path: Path = args.checkpoint
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

        def append_checkpoint(row: dict[str, Any]) -> None:
            with checkpoint_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                handle.flush()

        checkpoint_sink = append_checkpoint

    if not args.quiet:
        print(
            f"Transcript spike started: {len(videos)} videos × {len(selected)} "
            f"provider(s) [{', '.join(selected)}]; resuming past {len(completed)} completed job(s).",
            flush=True,
        )
    result["providers"] = run_scheduler(
        videos, languages, fetchers,
        pacing_min_seconds=args.pacing_min_seconds,
        pacing_max_seconds=args.pacing_max_seconds,
        max_retries=args.max_retries,
        retry_after_seconds=args.retry_after_seconds,
        reporter=None if args.quiet else lambda message: print(message, flush=True),
        checkpoint=checkpoint_sink,
        completed=completed,
    )
    result["completed_at"] = utc_now()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.report.write_text(render_report(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
