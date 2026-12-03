from pathlib import Path

from sqlalchemy import Engine

from velkgram.shared.adapters.postgres.signal import PostgresChangeSignal
from velkgram.shared.adapters.postgres.versions import bump_version as pg_bump
from velkgram.shared.adapters.signal_polling import PollingChangeSignal
from velkgram.shared.db import bump_version, connect, pg_transaction, transaction
from velkgram.shared.migrate import apply_migrations


async def test_signal_reports_only_changed_names(tmp_path: Path) -> None:
    conn = connect(tmp_path / "t.db")
    apply_migrations(conn, ["velkgram.shared"])
    signal = PollingChangeSignal(conn)
    assert await signal.changed() == {}
    assert await signal.changed() == {}
    with transaction(conn):
        bump_version(conn, "channels")
    assert await signal.changed() == {"channels": 1}
    assert await signal.changed() == {}


async def test_first_poll_does_not_report_existing_versions(tmp_path: Path) -> None:
    conn = connect(tmp_path / "t.db")
    apply_migrations(conn, ["velkgram.shared"])
    with transaction(conn):
        bump_version(conn, "wishlist")
    signal = PollingChangeSignal(conn)
    assert await signal.changed() == {}
    with transaction(conn):
        bump_version(conn, "wishlist")
    assert await signal.changed() == {"wishlist": 2}


async def test_postgres_signal_reports_only_changed_names(pg_engine: Engine) -> None:
    signal = PostgresChangeSignal(pg_engine)
    assert await signal.changed() == {}
    with pg_transaction(pg_engine) as conn:
        pg_bump(conn, "channels")
    assert await signal.changed() == {"channels": 1}
    assert await signal.changed() == {}


async def test_postgres_first_poll_does_not_report_existing_versions(pg_engine: Engine) -> None:
    with pg_transaction(pg_engine) as conn:
        pg_bump(conn, "wishlist")
    signal = PostgresChangeSignal(pg_engine)
    assert await signal.changed() == {}
    with pg_transaction(pg_engine) as conn:
        assert pg_bump(conn, "wishlist") == 2
    assert await signal.changed() == {"wishlist": 2}
