"""Connection helpers: SQLite (until the cutover) and the Postgres engine."""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Connection, Engine, create_engine


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Generator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def bump_version(conn: sqlite3.Connection, name: str) -> int:
    """Increment and return the version of `name`. Call inside `transaction`."""
    row = conn.execute(
        "INSERT INTO state_versions (name, version) VALUES (?, 1) "
        "ON CONFLICT(name) DO UPDATE SET version = version + 1 RETURNING version",
        (name,),
    ).fetchone()
    return int(row[0])


def read_versions(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT name, version FROM state_versions").fetchall()
    return {str(r[0]): int(r[1]) for r in rows}


# What the apps hand around as "the database": one SQLite connection, or the Postgres engine
# (thread-safe, it pools its own connections). `apps/storage.py` turns it into adapters.
Database = sqlite3.Connection | Engine


def make_engine(url: str, *, pool_size: int = 10, connect_timeout: int = 10) -> Engine:
    """Sync SQLAlchemy engine; `pool_pre_ping` survives Railway restarting Postgres."""
    return create_engine(
        url,
        pool_size=pool_size,
        pool_pre_ping=True,
        connect_args={"connect_timeout": connect_timeout},
    )


@contextmanager
def pg_transaction(engine: Engine) -> Generator[Connection]:
    """One Postgres transaction: commit on success, roll back on any error."""
    with engine.begin() as conn:
        yield conn
