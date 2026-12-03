import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine

from tests.fakes.repositories import InMemoryOfferRepository
from velkgram.apps.storage import MIGRATION_PACKAGES
from velkgram.offers.adapters.postgres.repository import PostgresOfferRepository
from velkgram.offers.adapters.sqlite.repository import SqliteOfferRepository
from velkgram.offers.domain.models import (
    CouponTier,
    MatchSource,
    Offer,
    OfferKind,
    OfferMatch,
    RetroRun,
    RetroStatus,
)
from velkgram.offers.ports.repository import OfferRepository
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations

T0 = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)


@dataclass
class Handle:
    repo: OfferRepository
    conn: sqlite3.Connection | None = None


@pytest.fixture(params=["memory", "sqlite", "postgres"])
def handle(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Handle]:
    if request.param == "memory":
        yield Handle(InMemoryOfferRepository())
        return
    if request.param == "postgres":
        engine: Engine = request.getfixturevalue("pg_engine")
        yield Handle(PostgresOfferRepository(engine))
        return
    conn = connect(tmp_path / "t.db")
    apply_migrations(conn, MIGRATION_PACKAGES)
    yield Handle(SqliteOfferRepository(conn), conn)
    conn.close()


def _offer(message_id: int = 1, channel_id: int = 10, **kw: object) -> Offer:
    base = Offer(
        channel_id=channel_id,
        message_id=message_id,
        posted_at=T0,
        title="SSD Kingston 1TB",
        price_cents=29990,
        store="amazon",
        main_link="https://amzn.to/x",
        has_photo=True,
        text="SSD Kingston 1TB R$ 299,90",
        norm_text="ssd kingston 1tb r$ 299,90",
        origin_channel_id=5,
        origin_message_id=6,
        sold_out=False,
        deleted=False,
        updated_at=T0,
    )
    return replace(base, **kw)  # type: ignore[arg-type]


def _match(
    wish_id: int = 1, message_id: int = 1, posted_at: datetime = T0, **kw: object
) -> OfferMatch:
    base = OfferMatch(wish_id, 10, message_id, 100, posted_at, MatchSource.live, T0)
    return replace(base, **kw)  # type: ignore[arg-type]


def test_upsert_then_get_round_trips(handle: Handle) -> None:
    o = _offer()
    handle.repo.upsert(o)
    assert handle.repo.get(10, 1) == o
    assert handle.repo.get(10, 2) is None


def test_upsert_replaces_existing(handle: Handle) -> None:
    handle.repo.upsert(_offer())
    changed = _offer(title="Outro", price_cents=None, text=None, norm_text=None, sold_out=True)
    handle.repo.upsert(changed)
    assert handle.repo.get(10, 1) == changed


def test_coupon_fields_round_trip_and_upsert_updates_them(handle: Handle) -> None:
    coupon = _offer(
        title="Cupom Shopee",
        price_cents=None,
        comparable=False,
        kind=OfferKind.coupon,
        coupons=("QIP98Q1ZXO", "ZAFADINHO10"),
        coupon_discount="R$ 10 OFF",
        coupon_min_cents=4000,
        coupon_scope="Selecionados",
        coupon_tiers=(
            CouponTier("R$ 10 OFF", 4000),
            CouponTier("10% OFF", 7900, 4000, ("SEMPRESAUDE", "PROMOSML")),
        ),
        redeem_link="https://s.shopee.com.br/a",
        cart_link="https://s.shopee.com.br/b",
    )
    handle.repo.upsert(coupon)
    assert handle.repo.get(10, 1) == coupon
    plain = _offer(title="Cupom Shopee")
    handle.repo.upsert(plain)
    assert handle.repo.get(10, 1) == plain


def test_mark_deleted(handle: Handle) -> None:
    handle.repo.upsert(_offer(1))
    handle.repo.upsert(_offer(2))
    handle.repo.upsert(_offer(3))
    handle.repo.mark_deleted(10, [1, 2], T0 + timedelta(hours=1))
    one, two, three = (handle.repo.get(10, i) for i in (1, 2, 3))
    assert one is not None and one.deleted and one.updated_at == T0 + timedelta(hours=1)
    assert two is not None and two.deleted
    assert three is not None and not three.deleted


def test_add_match_false_when_duplicate(handle: Handle) -> None:
    assert handle.repo.add_match(_match()) is True
    assert handle.repo.add_match(_match()) is False


def test_add_matches_inserts_batch_and_skips_duplicates(handle: Handle) -> None:
    handle.repo.add_match(_match(message_id=1))
    n = handle.repo.add_matches([_match(message_id=1), _match(message_id=2), _match(message_id=3)])
    assert n == 2
    assert len(handle.repo.priced_points(1)) == 3


def test_delete_matches_since_keeps_older(handle: Handle) -> None:
    handle.repo.add_match(_match(message_id=1, posted_at=T0))
    handle.repo.add_match(_match(message_id=2, posted_at=T0 + timedelta(days=1)))
    handle.repo.add_match(_match(wish_id=2, message_id=1))
    assert handle.repo.delete_matches(1, T0 + timedelta(hours=1)) == 1
    assert [p[0] for p in handle.repo.priced_points(1)] == [T0]
    assert len(handle.repo.priced_points(2)) == 1


def test_delete_matches_none_deletes_all(handle: Handle) -> None:
    handle.repo.add_match(_match(message_id=1))
    handle.repo.add_match(_match(message_id=2))
    assert handle.repo.delete_matches(1, None) == 2
    assert handle.repo.priced_points(1) == []


def test_priced_points_oldest_first_includes_unknown(handle: Handle) -> None:
    handle.repo.add_match(_match(message_id=1, posted_at=T0 + timedelta(days=1), price_cents=5))
    handle.repo.add_match(_match(message_id=2, posted_at=T0, price_cents=None))
    assert handle.repo.priced_points(1) == [(T0, None), (T0 + timedelta(days=1), 5)]


def test_iter_offers_with_text_batches_ordered(handle: Handle) -> None:
    for i in (5, 3, 1, 4, 2):
        handle.repo.upsert(_offer(i, posted_at=T0 + timedelta(minutes=i)))
    handle.repo.upsert(_offer(9, posted_at=T0 - timedelta(days=5)))
    batches = list(handle.repo.iter_offers_with_text(T0, 2))
    assert [len(b) for b in batches] == [2, 2, 1]
    assert [t.message_id for b in batches for t in b] == [1, 2, 3, 4, 5]
    first = batches[0][0]
    assert (first.channel_id, first.price_cents, first.norm_text) == (
        10,
        29990,
        "ssd kingston 1tb r$ 299,90",
    )
    assert first.posted_at == T0 + timedelta(minutes=1)


def test_iter_skips_null_text_and_deleted(handle: Handle) -> None:
    handle.repo.upsert(_offer(1))
    handle.repo.upsert(_offer(2, text=None, norm_text=None))
    handle.repo.upsert(_offer(3, deleted=True))
    ids = [t.message_id for b in handle.repo.iter_offers_with_text(T0, 10) for t in b]
    assert ids == [1]


def test_purge_text_before_counts_and_is_idempotent(handle: Handle) -> None:
    handle.repo.upsert(_offer(1, posted_at=T0 - timedelta(days=100)))
    handle.repo.upsert(_offer(2, posted_at=T0))
    assert handle.repo.purge_text_before(T0 - timedelta(days=1)) == 1
    assert handle.repo.purge_text_before(T0 - timedelta(days=1)) == 0
    old = handle.repo.get(10, 1)
    assert old is not None and old.text is None and old.norm_text is None
    new = handle.repo.get(10, 2)
    assert new is not None and new.text is not None


def _run(wish_id: int = 1, **kw: object) -> RetroRun:
    base = RetroRun(wish_id, "abc", RetroStatus.running, T0, None, None)
    return replace(base, **kw)  # type: ignore[arg-type]


def test_retro_run_save_get_list(handle: Handle) -> None:
    assert handle.repo.get_retro_run(1) is None
    handle.repo.save_retro_run(_run(1))
    handle.repo.save_retro_run(_run(2))
    done = _run(1, status=RetroStatus.done, finished_at=T0 + timedelta(seconds=3))
    handle.repo.save_retro_run(done)
    assert handle.repo.get_retro_run(1) == done
    failed = _run(2, status=RetroStatus.failed, error="boom")
    handle.repo.save_retro_run(failed)
    assert sorted(handle.repo.list_retro_runs(), key=lambda r: r.wish_id) == [done, failed]


def test_delete_retro_run_keeps_matches(handle: Handle) -> None:
    handle.repo.save_retro_run(_run(1))
    handle.repo.add_match(_match())
    handle.repo.delete_retro_run(1)
    assert handle.repo.get_retro_run(1) is None
    assert len(handle.repo.priced_points(1)) == 1


def test_delete_wish_data(handle: Handle) -> None:
    handle.repo.save_retro_run(_run(1))
    handle.repo.add_match(_match())
    handle.repo.add_match(_match(wish_id=2))
    handle.repo.delete_wish_data(1)
    assert handle.repo.get_retro_run(1) is None
    assert handle.repo.priced_points(1) == []
    assert len(handle.repo.priced_points(2)) == 1


def test_upsert_twice_reindexes_fts(tmp_path: Path) -> None:
    conn = connect(tmp_path / "t.db")
    apply_migrations(conn, MIGRATION_PACKAGES)
    repo = SqliteOfferRepository(conn)
    repo.upsert(_offer(title="t", text="kingston", norm_text="kingston"))
    id_before = conn.execute("SELECT id FROM offers").fetchone()[0]
    repo.upsert(_offer(title="t", text="samsung", norm_text="samsung"))

    def hits(term: str) -> int:
        q = "SELECT rowid FROM offers_fts WHERE offers_fts MATCH ?"
        return len(conn.execute(q, (term,)).fetchall())

    assert hits("kingston") == 0
    assert hits("samsung") == 1
    assert conn.execute("SELECT id FROM offers").fetchone()[0] == id_before
    conn.close()


def _recent(handle: Handle, since: datetime, limit: int = 500) -> list[int]:
    return [o.message_id for o in handle.repo.recent_store_offers("amazon", since, limit)]


def test_recent_store_offers_filters_window_kind_price_and_flags(handle: Handle) -> None:
    at = T0 + timedelta(hours=1)
    handle.repo.upsert(_offer(1, posted_at=T0 - timedelta(seconds=1)))  # before the window
    handle.repo.upsert(_offer(2, posted_at=T0))  # window start is inclusive
    handle.repo.upsert(_offer(3, posted_at=at, price_cents=None))
    handle.repo.upsert(_offer(4, posted_at=at, deleted=True))
    handle.repo.upsert(_offer(5, posted_at=at, sold_out=True))
    handle.repo.upsert(_offer(6, posted_at=at, store="shopee"))
    handle.repo.upsert(_offer(7, posted_at=at, kind=OfferKind.coupon, coupons=("X",)))
    handle.repo.upsert(_offer(8, posted_at=at))
    assert _recent(handle, T0) == [8, 2]


def test_recent_store_offers_is_newest_first_and_limited(handle: Handle) -> None:
    for i in range(1, 5):
        handle.repo.upsert(_offer(i, posted_at=T0 + timedelta(minutes=i)))
    assert _recent(handle, T0) == [4, 3, 2, 1]
    assert _recent(handle, T0, limit=2) == [4, 3]


def test_delete_offer_matches_removes_only_that_posts_matches(handle: Handle) -> None:
    handle.repo.add_match(_match(message_id=1))
    handle.repo.add_match(_match(message_id=2))
    handle.repo.add_match(_match(wish_id=2, message_id=1))
    assert handle.repo.delete_offer_matches(10, 1) == 2  # both wishes' matches of message 1
    assert len(handle.repo.priced_points(1)) == 1  # message 2 of wish 1 stays
    assert handle.repo.delete_offer_matches(10, 1) == 0  # idempotent


def test_postgres_ids_above_32_bits_and_coupon_array_round_trip(pg_engine: Engine) -> None:
    repo = PostgresOfferRepository(pg_engine)
    o = _offer(2**40 + 3, -1002345678901, coupons=("ABC10", "XYZ"), kind=OfferKind.coupon)
    repo.upsert(o)
    assert repo.get(o.channel_id, o.message_id) == o


def test_postgres_concurrent_upserts_of_one_offer_leave_one_row(pg_engine: Engine) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import text

    repo = PostgresOfferRepository(pg_engine)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: repo.upsert(_offer(1, title=f"SSD {n}")), range(8)))
    with pg_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM offers")).scalar_one() == 1
        assert conn.execute(text("SELECT count(*) FROM offer_codes")).scalar_one() <= 1


def test_postgres_add_matches_counts_only_new_rows(pg_engine: Engine) -> None:
    repo = PostgresOfferRepository(pg_engine)
    first = OfferMatch(1, 10, 1, 100, T0, MatchSource.live, T0)
    second = OfferMatch(1, 10, 2, 100, T0, MatchSource.live, T0)
    assert repo.add_matches([first, second]) == 2
    assert repo.add_matches([first, second]) == 0
    assert repo.add_match(first) is False


def test_postgres_a_link_too_long_to_index_is_stored_as_none(pg_engine: Engine) -> None:
    import random
    import string

    rnd = random.Random(1)
    link = "https://x.com/" + "".join(rnd.choices(string.ascii_letters + string.digits, k=6000))
    repo = PostgresOfferRepository(pg_engine)
    repo.upsert(_offer(1, main_link=link))
    stored = repo.get(10, 1)
    assert stored is not None and stored.main_link is None
    repo.upsert(_offer(2, main_link="https://x.com/ok"))
    stored = repo.get(10, 2)
    assert stored is not None and stored.main_link == "https://x.com/ok"


def test_postgres_nul_bytes_in_an_offer_are_dropped_not_fatal(pg_engine: Engine) -> None:
    repo = PostgresOfferRepository(pg_engine)
    repo.upsert(
        _offer(
            1,
            title="SSD\x00 1TB",
            text="texto\x00 longo",
            kind=OfferKind.coupon,
            coupons=("AB\x00C",),
            store="am\x00azon",
        )
    )
    stored = repo.get(10, 1)
    assert stored is not None
    assert (stored.title, stored.text, stored.coupons, stored.store) == (
        "SSD 1TB",
        "texto longo",
        ("ABC",),
        "amazon",
    )


def test_postgres_add_matches_handles_more_rows_than_one_statement_allows(
    pg_engine: Engine,
) -> None:
    repo = PostgresOfferRepository(pg_engine)
    many = [OfferMatch(w, 10, 1, 100, T0, MatchSource.live, T0) for w in range(1, 12001)]
    assert repo.add_matches(many) == 12000  # 84,000 parameters in one statement would fail
    assert repo.add_matches(many) == 0
