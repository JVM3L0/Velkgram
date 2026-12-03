from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy import Engine

from velkgram.alerting import AlertRepository
from velkgram.alerting.adapters.postgres.queries import PostgresAlertQueries
from velkgram.alerting.adapters.postgres.repository import PostgresAlertRepository
from velkgram.alerting.adapters.sqlite.queries import SqliteAlertQueries
from velkgram.alerting.adapters.sqlite.repository import SqliteAlertRepository
from velkgram.alerting.ports.queries import AlertQueries
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations


@dataclass
class Stack:
    """An alert repository and its read queries over one database."""

    repo: AlertRepository
    queries: AlertQueries


@pytest.fixture(params=["sqlite", "postgres"])
def stack(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Stack]:
    if request.param == "postgres":
        engine: Engine = request.getfixturevalue("pg_engine")
        yield Stack(PostgresAlertRepository(engine), PostgresAlertQueries(engine))
        return
    conn = connect(tmp_path / "t.db")
    apply_migrations(conn, ["velkgram.shared", "velkgram.alerting"])
    yield Stack(SqliteAlertRepository(conn), SqliteAlertQueries(conn))
    conn.close()
