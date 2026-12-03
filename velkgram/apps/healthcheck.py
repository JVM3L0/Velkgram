"""Container healthcheck: exit 0 only if the collector heartbeat is fresh and not fatal."""

import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from velkgram.ingestion import Heartbeat
from velkgram.ingestion.adapters.postgres.queries import PostgresIngestionQueries
from velkgram.ingestion.adapters.sqlite.queries import SqliteIngestionQueries
from velkgram.shared.config import load_settings
from velkgram.shared.db import make_engine

MAX_AGE = timedelta(seconds=90)


def healthcheck(h: Heartbeat | None, now: datetime) -> int:
    if h is None or h.connection_state == "fatal":
        return 1
    return 0 if now - h.last_seen < MAX_AGE else 1


def _heartbeat_postgres(url: str) -> Heartbeat | None:
    engine = make_engine(url, pool_size=1, connect_timeout=5)
    try:
        return PostgresIngestionQueries(engine).heartbeat()
    finally:
        engine.dispose()


def _heartbeat_sqlite(path: Path) -> Heartbeat | None:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        return SqliteIngestionQueries(conn).heartbeat()
    finally:
        conn.close()


def main() -> int:
    settings = load_settings(os.environ)
    try:
        if settings.database_url:
            heartbeat = _heartbeat_postgres(settings.database_url)
        elif settings.db_path.exists():
            heartbeat = _heartbeat_sqlite(settings.db_path)
        else:
            return 1
    except (sqlite3.Error, SQLAlchemyError):
        return 1
    return healthcheck(heartbeat, datetime.now(UTC))


if __name__ == "__main__":
    raise SystemExit(main())
