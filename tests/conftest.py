from __future__ import annotations

import os
from collections.abc import Generator

import psycopg
import pytest

from video_library import db
from video_library.storage import Storage

TEST_DSN_ENV = "VIDEO_LIBRARY_TEST_DSN"


def _test_dsn() -> str | None:
    return os.environ.get(TEST_DSN_ENV)


@pytest.fixture(scope="session")
def migrated_dsn() -> str:
    dsn = _test_dsn()
    if not dsn:
        pytest.skip(f"{TEST_DSN_ENV} is not set")
    with db.connect(dsn) as conn:
        db.reset(conn)
        db.migrate(conn)
        conn.commit()
    return dsn


@pytest.fixture
def conn(migrated_dsn: str) -> Generator[psycopg.Connection]:
    """A connection whose work is always rolled back.

    Every test starts from the same schema and leaves nothing behind, so tests
    cannot pass because of each other's rows.
    """
    with psycopg.connect(migrated_dsn) as connection:
        yield connection
        connection.rollback()


@pytest.fixture
def storage(conn: psycopg.Connection) -> Storage:
    return Storage(conn)
