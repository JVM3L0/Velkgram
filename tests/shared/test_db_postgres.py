import os
from collections.abc import Generator

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

from velkgram.shared.config import normalize_database_url
from velkgram.shared.db import make_engine, pg_transaction

URL = os.environ.get("DATABASE_URL_TEST")
pytestmark = pytest.mark.skipif(URL is None, reason="DATABASE_URL_TEST is not set")


@pytest.fixture
def engine() -> Generator[Engine]:
    assert URL is not None
    eng = make_engine(normalize_database_url(URL))
    with eng.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS tx_probe"))
        conn.execute(text("CREATE TABLE tx_probe (n int)"))
    yield eng
    with eng.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS tx_probe"))
    eng.dispose()


def _count(engine: Engine) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text("SELECT count(*) FROM tx_probe")).scalar_one())


def test_transaction_commits(engine: Engine) -> None:
    with pg_transaction(engine) as conn:
        conn.execute(text("INSERT INTO tx_probe VALUES (1)"))
    assert _count(engine) == 1


def test_transaction_rolls_back_on_error(engine: Engine) -> None:
    with pytest.raises(RuntimeError), pg_transaction(engine) as conn:
        conn.execute(text("INSERT INTO tx_probe VALUES (1)"))
        raise RuntimeError("boom")
    assert _count(engine) == 0
