"""The CLI entry point.

This is a façade (ADR-0007): cron, systemd and a future HTTP/MCP surface are
different *callers* of the same operations, not different programs. It therefore
parses arguments, calls `services`, and prints — it decides nothing.
"""

from __future__ import annotations

import argparse
import os
import signal
import socket
import sys
from collections.abc import Sequence
from pathlib import Path
from threading import Event

from video_library import db
from video_library.adapters.codex import DEFAULT_TIMEOUT_SECONDS
from video_library.adapters.registry import resolve_llm_selection
from video_library.adapters.youtube_api import YouTubeTranscriptApiProvider
from video_library.adapters.youtube_metadata import OEmbedMetadataProvider
from video_library.adapters.yt_dlp import YtDlpSubtitleProvider
from video_library.adapters.yt_dlp_discovery import YtDlpDiscoveryProvider
from video_library.models import SourceType
from video_library.services import (
    SourceRefError,
    add_source,
    enqueue_due_source_syncs,
    ingest_refs,
)
from video_library.storage import Storage
from video_library.worker import (
    _safe_load_probe_video_id,
    run_daemon,
    run_enrichment_worker,
    run_metadata_worker,
    run_transcript_worker,
)


def _localhost_host(value: str) -> str:
    if value != "127.0.0.1":
        raise argparse.ArgumentTypeError(
            "the read-only viewer only accepts 127.0.0.1; public interfaces are forbidden"
        )
    return value


def _positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def _resolve_timeout(args: argparse.Namespace, settings: dict[str, str]) -> int:
    if args.timeout is not None:
        return args.timeout
    value = settings.get("llm.timeout")
    if value is not None:
        try:
            return int(value)
        except (ValueError, TypeError):
            pass
    return DEFAULT_TIMEOUT_SECONDS


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="video-library", description=__doc__)
    parser.add_argument(
        "--dsn",
        help="PostgreSQL DSN. Defaults to $VIDEO_LIBRARY_DSN.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("migrate", help="apply pending migrations")

    source_add = sub.add_parser("source-add", help="register a playlist or channel source")
    source_add.add_argument("ref", help="playlist ID (PL.../UU...) or channel ID (UC...)")
    source_add.add_argument(
        "--type",
        dest="source_type",
        choices=[item.value for item in SourceType],
        default=SourceType.PLAYLIST.value,
    )
    source_add.add_argument("--title")

    sub.add_parser("source-list", help="list registered sources")

    source_sync_due = sub.add_parser(
        "source-sync-due", help="enqueue scheduled playlist/channel scans that are due"
    )
    source_sync_due.add_argument("--limit", type=int, default=100)

    ingest = sub.add_parser("ingest", help="import videos from URLs/IDs or a link-list file")
    ingest.add_argument("refs", nargs="*", help="video URLs or IDs")
    ingest.add_argument("--file", dest="links_file", help="file with one URL/ID per line")

    worker = sub.add_parser("worker", help="run a bounded queue pass or the worker daemon")
    mode = worker.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", default=True, help=argparse.SUPPRESS)
    mode.add_argument("--loop", action="store_true", help="run continuously across all queues")
    worker.add_argument(
        "--queue", choices=["transcript", "enrichment", "metadata"], default="transcript"
    )
    worker.add_argument("--agent", default=None, help="LLM agent for the enrichment queue")
    worker.add_argument("--model", default=None, help="LLM model for the enrichment queue")
    worker.add_argument(
        "--reasoning-effort",
        default=None,
        help="Reasoning effort, always sent explicitly and stored with the artifact",
    )
    worker.add_argument(
        "--timeout",
        type=int,
        default=None,
        help="Per-call LLM timeout in seconds for the enrichment queue (default: from settings or 1200)",
    )
    worker.add_argument("--max-jobs", type=int, default=10)
    worker.add_argument(
        "--languages",
        default="en",
        help="Comma-separated language preference, most preferred first",
    )
    worker.add_argument("--owner", default="worker-1")
    worker.add_argument(
        "--poll-interval",
        type=_positive_float,
        default=5.0,
        help="Initial idle polling interval in seconds for --loop",
    )
    worker.add_argument(
        "--worker-id",
        help="Heartbeat and lease identity for --loop (defaults to hostname-pid)",
    )

    sub.add_parser("status", help="show what is actually stored")

    serve = sub.add_parser("serve", help="serve the local read-only library viewer")
    serve.add_argument("--host", type=_localhost_host, default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return _run(_build_parser().parse_args(_arguments_with_default(argv)))
    except (db.MigrationError, SourceRefError) as error:
        # These are the operator's problem, not a bug. A traceback would bury the
        # one line they need.
        print(f"error: {error}", file=sys.stderr)
        return 2


def _arguments_with_default(argv: Sequence[str] | None) -> list[str]:
    arguments = list(sys.argv[1:] if argv is None else argv)
    return arguments or ["serve"]


def _run(args: argparse.Namespace) -> int:
    dsn = args.dsn or db.dsn_from_env()

    if args.command == "serve":
        import uvicorn

        from video_library.web import create_app

        uvicorn.run(create_app(dsn), host=args.host, port=args.port)
        return 0

    with db.connect(dsn) as conn:
        if args.command == "migrate":
            applied = db.migrate(conn)
            conn.commit()
            print("already up to date" if not applied else f"applied: {', '.join(applied)}")
            return 0

        storage = Storage(conn)

        if args.command == "source-add":
            source_id = add_source(
                storage,
                ref=args.ref,
                source_type=SourceType(args.source_type),
                title=args.title,
            )
            conn.commit()
            print(f"source {source_id}")
            return 0

        if args.command == "source-sync-due":
            due, queued = enqueue_due_source_syncs(storage, limit=args.limit)
            conn.commit()
            print(f"due {due}  queued {queued}  already active {due - queued}")
            return 0

        if args.command == "ingest":
            refs = list(args.refs)
            if args.links_file:
                refs.extend(Path(args.links_file).read_text("utf-8").splitlines())
            if not refs:
                print("error: give at least one URL/ID or --file", file=sys.stderr)
                return 2
            report = ingest_refs(storage, refs)
            conn.commit()
            print(f"seen {report.seen}  new {report.new}  already present {report.already_present}")
            return 0

        if args.command == "worker" and args.loop:
            providers = [
                YouTubeTranscriptApiProvider(),
                YtDlpSubtitleProvider(),
            ]
            llm_settings = storage.get_settings("llm.")
            spec, model, effort = resolve_llm_selection(
                llm_settings, cli_agent=args.agent,
                cli_model=args.model, cli_effort=args.reasoning_effort,
            )
            timeout = _resolve_timeout(args, llm_settings)
            llm = spec.factory(model=model, reasoning_effort=effort, timeout_seconds=timeout)
            storage.set_setting("llm.active.agent", spec.name)
            storage.set_setting("llm.active.model", model)
            storage.set_setting("llm.active.reasoning_effort", effort)
            storage.set_setting("llm.active.timeout", str(timeout))
            conn.commit()
            metadata_provider = OEmbedMetadataProvider()
            languages = [item.strip() for item in args.languages.split(",") if item.strip()]
            worker_id = args.worker_id or f"{socket.gethostname()}-{os.getpid()}"
            stop_event = Event()

            def request_stop(_signum: int, _frame: object) -> None:
                stop_event.set()

            watched_signals = (signal.SIGINT, signal.SIGTERM)
            previous_handlers = {
                watched: signal.signal(watched, request_stop) for watched in watched_signals
            }
            try:
                run_daemon(
                    storage,
                    providers=providers,
                    llm=llm,
                    metadata_provider=metadata_provider,
                    discovery_provider=YtDlpDiscoveryProvider(),
                    worker_id=worker_id,
                    poll_interval=args.poll_interval,
                    sleep=stop_event.wait,
                    stop=stop_event,
                    languages=languages,
                )
            finally:
                for watched, previous in previous_handlers.items():
                    signal.signal(watched, previous)
            print(f"worker {worker_id} stopped")
            return 0

        if args.command == "worker" and args.queue == "enrichment":
            llm_settings = storage.get_settings("llm.")
            spec, model, effort = resolve_llm_selection(
                llm_settings, cli_agent=args.agent,
                cli_model=args.model, cli_effort=args.reasoning_effort,
            )
            timeout = _resolve_timeout(args, llm_settings)
            report = run_enrichment_worker(
                storage,
                spec.factory(model=model, reasoning_effort=effort, timeout_seconds=timeout),
                max_jobs=args.max_jobs,
                owner=args.owner,
                commit=conn.commit,
            )
            print(
                f"claimed {report.claimed}  summarized {report.written}  "
                f"already cached {report.cached}  failed {report.failed}  "
                f"new topic proposals {report.proposals}"
            )
            print(f"tokens: {report.input_tokens} in / {report.output_tokens} out")
            return 0 if report.failed == 0 else 3

        if args.command == "worker" and args.queue == "metadata":
            report = run_metadata_worker(
                storage,
                OEmbedMetadataProvider(),
                max_jobs=args.max_jobs,
                owner=args.owner,
                commit=conn.commit,
            )
            print(
                f"claimed {report.claimed}  stored {report.stored}  "
                f"not found {report.not_found}  failed {report.failed}  "
                f"deferred {report.deferred}"
            )
            if report.blocked:
                print(
                    f"STOPPED: metadata endpoint {report.circuit_opened_on} — remaining "
                    f"work deferred, not failed. Re-run later.",
                    file=sys.stderr,
                )
                return 3
            return 0

        if args.command == "worker":
            providers = [
                YouTubeTranscriptApiProvider(),
                YtDlpSubtitleProvider(),
            ]
            languages = [item.strip() for item in args.languages.split(",") if item.strip()]
            # Read the same setting the daemon reads. A deliberately unset
            # probe is silent; a broken read is logged and falls through to
            # "no probe" (escalation without a probe is the documented safe
            # fallback). Sharing the helper keeps the two entrypoints from
            # disagreeing on what the probe is.
            probe_video_id = _safe_load_probe_video_id(storage, queue="transcript")
            report = run_transcript_worker(
                storage,
                providers,
                languages=languages,
                max_jobs=args.max_jobs,
                owner=args.owner,
                commit=conn.commit,
                probe_video_id=probe_video_id,
            )
            print(
                f"claimed {report.claimed}  stored {report.stored}  "
                f"not found {report.not_found}  failed {report.failed}  "
                f"deferred {report.deferred}"
            )
            if report.errors:
                classes = ", ".join(f"{k}: {v}" for k, v in sorted(report.errors.items()))
                print(f"error classes: {classes}")
            if report.blocked:
                # Say it plainly. A run that stopped early but printed a tidy
                # summary is how a block gets mistaken for a finished batch.
                print(
                    f"STOPPED: provider {report.circuit_opened_on} — remaining work "
                    f"deferred, not failed. Re-run later.",
                    file=sys.stderr,
                )
                return 3
            return 0

        if args.command == "status":
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                      (SELECT count(*) FROM videos) AS videos,
                      (SELECT count(*) FROM transcripts) AS transcripts,
                      (SELECT count(*) FROM artifacts) AS artifacts,
                      (SELECT count(*) FROM jobs WHERE state IN ('pending','deferred'))
                        AS jobs_waiting
                    """
                )
                videos, transcripts, artifacts, waiting = cur.fetchone()  # type: ignore[misc]
                cur.execute("SELECT state, count(*) FROM videos GROUP BY state ORDER BY 1")
                states = cur.fetchall()
            print(
                f"videos {videos}  transcripts {transcripts}  "
                f"artifacts {artifacts}  jobs waiting {waiting}"
            )
            for state, count in states:
                print(f"  {state:<20} {count}")
            return 0

        if args.command == "source-list":
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT p.id, p.source_type, p.youtube_ref, p.title,
                           count(pv.id) FILTER (WHERE pv.state = 'present') AS videos
                      FROM playlists p
                      LEFT JOIN playlist_videos pv ON pv.playlist_id = p.id
                     GROUP BY p.id
                     ORDER BY p.id
                    """
                )
                rows = cur.fetchall()
            if not rows:
                print("no sources registered")
                return 0
            for source_id, source_type, ref, title, videos in rows:
                print(
                    f"{source_id:>4}  {source_type:<9}  {ref:<26}  {videos:>5} videos  {title or ''}"
                )
            return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
