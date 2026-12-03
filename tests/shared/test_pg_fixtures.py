import os

from sqlalchemy import Engine, text


def _scalar(engine: Engine, sql: str) -> object:
    with engine.connect() as conn:
        return conn.execute(text(sql)).scalar_one()


def test_each_worker_gets_its_own_database(pg_engine: Engine) -> None:
    worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
    assert f"vg_{worker}_t" == _scalar(pg_engine, "SELECT current_database()")


def test_a_table_written_by_one_test_is_gone_in_the_next_a(pg_engine: Engine) -> None:
    with pg_engine.begin() as conn:
        conn.execute(text("CREATE TABLE isolation_probe (n int)"))
        conn.execute(text("INSERT INTO isolation_probe VALUES (1)"))


def test_a_table_written_by_one_test_is_gone_in_the_next_b(pg_engine: Engine) -> None:
    assert _scalar(pg_engine, "SELECT to_regclass('isolation_probe') IS NULL") is True
