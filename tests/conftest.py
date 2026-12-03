"""Postgres fixtures: one template database per xdist worker, one fresh copy per test."""

import os
import re
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url

from velkgram.shared.config import normalize_database_url
from velkgram.shared.db import make_engine
from velkgram.shared.migrate import upgrade_head


def _worker() -> str:
    return re.sub(r"\W", "_", os.environ.get("PYTEST_XDIST_WORKER", "main"))


def _base_url() -> str:
    url = os.environ.get("DATABASE_URL_TEST")
    if not url:
        pytest.skip("DATABASE_URL_TEST is not set")
    return normalize_database_url(url)


def _admin(base: str) -> Engine:
    return make_engine(base, pool_size=1).execution_options(isolation_level="AUTOCOMMIT")  # type: ignore[return-value]


def _url_for(base: str, database: str) -> str:
    return make_url(base).set(database=database).render_as_string(hide_password=False)


def _drop(admin: Engine, database: str) -> None:
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))


@pytest.fixture(scope="session")
def pg_template() -> Iterator[str]:
    """Template database with every migration applied; built once per worker."""
    base = _base_url()
    name = f"vg_{_worker()}_tpl"
    admin = _admin(base)
    _drop(admin, name)
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    engine = make_engine(_url_for(base, name), pool_size=1)
    try:
        upgrade_head(engine)
    finally:
        engine.dispose()
    yield name
    _drop(admin, name)
    admin.dispose()


@pytest.fixture
def pg_engine(pg_template: str) -> Iterator[Engine]:
    """A fresh migrated database for one test, private to this xdist worker."""
    base = _base_url()
    name = f"vg_{_worker()}_t"
    admin = _admin(base)
    _drop(admin, name)
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE "{pg_template}"'))
    engine = make_engine(_url_for(base, name), pool_size=5)
    try:
        yield engine
    finally:
        engine.dispose()
        _drop(admin, name)
        admin.dispose()


@pytest.fixture(scope="module")
def pg_engine_module(pg_template: str) -> Iterator[Engine]:
    """A migrated database shared by one test module (volume tests build theirs once)."""
    base = _base_url()
    name = f"vg_{_worker()}_mod"
    admin = _admin(base)
    _drop(admin, name)
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE "{pg_template}"'))
    engine = make_engine(_url_for(base, name), pool_size=5)
    try:
        yield engine
    finally:
        engine.dispose()
        _drop(admin, name)
        admin.dispose()
