"""The CLI entry point.

This is a façade (ADR-0007): cron, systemd and a future HTTP/MCP surface are
different *callers* of the same operations, not different programs. It therefore
parses arguments, calls `services`, and prints — it decides nothing.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from video_library import db
from video_library.models import SourceType
from video_library.services import SourceRefError, add_source
from video_library.storage import Storage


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

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return _run(_build_parser().parse_args(argv))
    except (db.MigrationError, SourceRefError) as error:
        # These are the operator's problem, not a bug. A traceback would bury the
        # one line they need.
        print(f"error: {error}", file=sys.stderr)
        return 2


def _run(args: argparse.Namespace) -> int:
    dsn = args.dsn or db.dsn_from_env()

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
                print(f"{source_id:>4}  {source_type:<9}  {ref:<26}  {videos:>5} videos  {title or ''}")
            return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
