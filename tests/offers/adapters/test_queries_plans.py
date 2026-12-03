"""The same-product lookups must start from the product link or the model code, never from a
scan of every recent offer (that cost ~10 ms per card, 30 cards per feed page)."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from velkgram.apps.storage import MIGRATION_PACKAGES
from velkgram.offers.adapters.sqlite.queries import model_code_sql, store_product_sql
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = connect(tmp_path / "t.db")
    apply_migrations(c, MIGRATION_PACKAGES)
    yield c
    c.close()


def _plan(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> list[str]:
    return [str(r["detail"]) for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params)]


def _step(plan: list[str], table: str) -> str:
    [line] = [d for d in plan if d.split(" ")[1] == table]
    return line


@pytest.mark.parametrize("windowed", [True, False])
def test_store_product_lookup_enters_offers_through_the_link_index(
    conn: sqlite3.Connection, windowed: bool
) -> None:
    params: tuple[object, ...] = ("https://x/p",) + (
        ("2026-11-20T00:00:00.000000Z",) if windowed else ()
    )
    plan = _plan(conn, store_product_sql(windowed), params)
    assert "idx_offers_main_link" in _step(plan, "o"), plan
    assert "idx_product_links_store_product" in _step(plan, "p"), plan
    assert not any(d.startswith("SCAN o") for d in plan), plan


@pytest.mark.parametrize("windowed", [True, False])
def test_model_code_lookup_starts_from_the_code_index(
    conn: sqlite3.Connection, windowed: bool
) -> None:
    params: tuple[object, ...] = ("AAA111", "BBB222") + (
        ("2026-11-20T00:00:00.000000Z",) if windowed else ()
    )
    plan = _plan(conn, model_code_sql(2, windowed), params)
    assert "idx_offer_codes_code" in _step(plan, "c"), plan
    assert plan.index(_step(plan, "c")) < plan.index(_step(plan, "o")), plan
    assert "kind_feed" not in _step(plan, "o") and "posted_at" not in _step(plan, "o"), plan
