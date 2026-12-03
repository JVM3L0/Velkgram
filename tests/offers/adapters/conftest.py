import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from velkgram.apps.storage import MIGRATION_PACKAGES
from velkgram.offers.adapters.postgres.links import PostgresLinkRepository
from velkgram.offers.adapters.postgres.queries import PostgresOfferQueries
from velkgram.offers.adapters.postgres.repository import PostgresOfferRepository
from velkgram.offers.adapters.sqlite.links import SqliteLinkRepository
from velkgram.offers.adapters.sqlite.queries import SqliteOfferQueries
from velkgram.offers.adapters.sqlite.repository import SqliteOfferRepository
from velkgram.offers.ports.links import LinkRepository
from velkgram.offers.ports.queries import OfferQueries
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations


@dataclass
class Db:
    """One database of either backend; tests build repositories and queries through it."""

    backend: str
    sqlite_conn: sqlite3.Connection | None = None
    engine: Engine | None = None

    def queries(self) -> OfferQueries:
        if self.engine is not None:
            return PostgresOfferQueries(self.engine)
        assert self.sqlite_conn is not None
        return SqliteOfferQueries(self.sqlite_conn)

    def repo(self) -> PostgresOfferRepository | SqliteOfferRepository:
        if self.engine is not None:
            return PostgresOfferRepository(self.engine)
        assert self.sqlite_conn is not None
        return SqliteOfferRepository(self.sqlite_conn)

    def links(self) -> LinkRepository:
        if self.engine is not None:
            return PostgresLinkRepository(self.engine)
        assert self.sqlite_conn is not None
        return SqliteLinkRepository(self.sqlite_conn)

    @property
    def sqlite(self) -> sqlite3.Connection:
        """The raw SQLite connection, for tests about SQLite-only behaviour (query plans)."""
        if self.sqlite_conn is None:
            pytest.skip("SQLite-specific")
        return self.sqlite_conn

    def sql(self, statement: str, **params: object) -> list[tuple[object, ...]]:
        """Run a read statement with `:name` parameters on either backend."""
        if self.engine is not None:
            with self.engine.connect() as c:
                return [tuple(r) for r in c.execute(text(statement), params)]
        assert self.sqlite_conn is not None
        return [tuple(r) for r in self.sqlite_conn.execute(statement, params)]


@pytest.fixture(params=["sqlite", "postgres"])
def conn(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Db]:
    if request.param == "postgres":
        yield Db("postgres", engine=request.getfixturevalue("pg_engine"))
        return
    c = connect(tmp_path / "t.db")
    apply_migrations(c, MIGRATION_PACKAGES)
    yield Db("sqlite", sqlite_conn=c)
    c.close()
