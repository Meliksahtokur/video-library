"""Connections and migrations.

Migrations are plain SQL files applied in filename order, inside a transaction,
and recorded in ``schema_migrations``. There is no ORM and no autogeneration on
purpose: the constraints in ``migrations/*.sql`` are the source of truth for
idempotency, so they are written by hand and read by hand.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
_MIGRATION_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")

BOOTSTRAP_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     text PRIMARY KEY,
    checksum    text NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now()
)
"""


class MigrationError(RuntimeError):
    """A migration cannot be applied safely."""


@dataclass(frozen=True)
class Migration:
    version: str
    path: Path
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def dsn_from_env(env: dict[str, str] | None = None) -> str:
    source = os.environ if env is None else env
    dsn = source.get("VIDEO_LIBRARY_DSN")
    if not dsn:
        raise MigrationError(
            "VIDEO_LIBRARY_DSN is not set. Point it at a PostgreSQL database, "
            "e.g. postgresql:///video_library"
        )
    return dsn


@contextmanager
def connect(dsn: str) -> Generator[psycopg.Connection]:
    with psycopg.connect(dsn) as conn:
        yield conn


def load_migrations(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    if not directory.is_dir():
        raise MigrationError(f"migrations directory not found: {directory}")

    migrations: list[Migration] = []
    seen_versions: dict[str, Path] = {}
    for path in sorted(directory.glob("*.sql")):
        match = _MIGRATION_NAME.match(path.name)
        if match is None:
            raise MigrationError(
                f"migration filename must look like 0001_snake_case.sql: {path.name}"
            )
        version = match.group(1)
        if version in seen_versions:
            raise MigrationError(
                f"duplicate migration version {version}: "
                f"{seen_versions[version].name} and {path.name}"
            )
        seen_versions[version] = path
        migrations.append(Migration(version=version, path=path, sql=path.read_text("utf-8")))
    return migrations


def applied_migrations(conn: psycopg.Connection) -> dict[str, str]:
    with conn.cursor() as cur:
        cur.execute(BOOTSTRAP_SQL)
        cur.execute("SELECT version, checksum FROM schema_migrations")
        return {version: checksum for version, checksum in cur.fetchall()}


def migrate(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations. Returns the versions applied, in order."""
    migrations = load_migrations(directory)
    already = applied_migrations(conn)

    # An edited migration that has already run is a silent schema divergence: this
    # database and a fresh one would not match. Refuse rather than guess.
    for migration in migrations:
        recorded = already.get(migration.version)
        if recorded is not None and recorded != migration.checksum:
            raise MigrationError(
                f"migration {migration.version} ({migration.path.name}) changed after "
                f"it was applied. Add a new migration instead of editing this one."
            )

    applied: list[str] = []
    for migration in migrations:
        if migration.version in already:
            continue
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(migration.sql)  # type: ignore[arg-type]
                cur.execute(
                    "INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)",
                    (migration.version, migration.checksum),
                )
        applied.append(migration.version)
    return applied


def reset(conn: psycopg.Connection) -> None:
    """Drop everything in the public schema. Test/dev only."""
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE")
        cur.execute("CREATE SCHEMA public")
    conn.commit()
