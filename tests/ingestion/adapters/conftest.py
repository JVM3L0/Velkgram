from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine

from tests.fakes.clock import FakeClock
from velkgram.ingestion import IngestionQueries, MessageRepository
from velkgram.ingestion.adapters.postgres.queries import PostgresIngestionQueries
from velkgram.ingestion.adapters.postgres.repository import PostgresMessageRepository
from velkgram.ingestion.adapters.sqlite.queries import SqliteIngestionQueries
from velkgram.ingestion.adapters.sqlite.repository import SqliteMessageRepository
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations


@dataclass
class Stack:
    """A message repository and its read queries over one database."""

    repo: MessageRepository
    queries: IngestionQueries


@pytest.fixture(params=["sqlite", "postgres"])
def stack(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Stack]:
    clock = FakeClock(datetime(2026, 11, 3, 12, 0, tzinfo=UTC))
    if request.param == "postgres":
        engine: Engine = request.getfixturevalue("pg_engine")
        yield Stack(PostgresMessageRepository(engine, clock), PostgresIngestionQueries(engine))
        return
    conn = connect(tmp_path / "t.db")
    apply_migrations(conn, ["velkgram.shared", "velkgram.ingestion"])
    yield Stack(SqliteMessageRepository(conn, clock), SqliteIngestionQueries(conn))
    conn.close()
