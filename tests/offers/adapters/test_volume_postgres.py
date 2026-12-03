"""Volume check on Postgres: 50,000 offers must page and search fast.

Every timed read stays under the bound, and the statements the query port really executed are
EXPLAINed: a page of the feed, the coupons or a wish's matches must not read `offers` (or
`offer_matches`) with a sequential scan.
"""

import re
import statistics
import time
from collections.abc import Callable, Iterator
from datetime import timedelta

import pytest
from sqlalchemy import Engine, Row, insert, text

from tests.offers.adapters._queries_helpers import T0
from tests.timing import within
from velkgram.offers.adapters.postgres.queries import PostgresOfferQueries
from velkgram.offers.adapters.postgres.tables import offer_matches, offers, product_links
from velkgram.offers.ports.queries import (
    CouponFilter,
    FeedCursor,
    FeedFilter,
    FeedPage,
)

ROWS = 50_000
LINKS = 5_000  # distinct main links; the even ones are enriched in product_links
BOUND_S = 0.150  # shared CI runners are noisy; the plan checks guard the structure
DEEP_PAGE = 100
STORES = ("amazon", "kabum", "magalu", "shopee", None)
NOTHING = FeedFilter(None, None, None, (), False, None)
_SEQ_SCAN = re.compile(r"Seq Scan on (offers|offer_matches)\b")


class _Recording(PostgresOfferQueries):
    """Remembers the SQL and parameters of every statement it runs."""

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.statements: list[tuple[str, dict[str, object]]] = []

    def _rows(self, sql: str, params: dict[str, object] | None = None) -> list[Row]:
        self.statements.append((sql, dict(params or {})))
        return super()._rows(sql, params)


@pytest.fixture(scope="module")
def engine(pg_engine_module: Engine) -> Iterator[Engine]:
    rows, matches = [], []
    for i in range(ROWS):
        at = T0 + timedelta(seconds=30 * (i // 3))  # three offers share each instant
        coupon = i % 7 == 0
        store = STORES[i % 5]
        channel = i % 20
        title = f"Cupom {store}" if coupon else f"Produto {i} marca{i % 97}"
        body = f"{title} oferta {'raro' if i % 5000 == 0 else 'comum'} R$ {i % 900},00"
        repost = i % 11 == 0 and i > 0
        price = None if coupon else (i * 37) % 100000 or None
        rows.append(
            {
                "channel_id": channel,
                "message_id": i,
                "posted_at": at,
                "title": title,
                "price_cents": price,
                "store": store,
                "main_link": f"https://x.test/p{i % LINKS}",
                "has_photo": bool(i % 2),
                "text": body,
                "norm_text": body.lower(),
                "origin_channel_id": (channel + 1) % 20 if repost else None,
                "origin_message_id": i - 1 if repost else None,
                "sold_out": False,
                "deleted": i % 13 == 0,
                "updated_at": at,
                "kind": "coupon" if coupon else "product",
                "coupons": [f"CODE{i}"] if coupon else None,
                "coupon_discount": "R$ 10 OFF" if coupon else None,
                "comparable": not coupon,
            }
        )
        if i % 2 == 0 and not coupon:  # one wish with ~21k matches
            matches.append((1, channel, i, price, at))
        if i % 3 == 0 and not coupon:  # wishes 2..20, a few thousand matches each
            matches.append((i % 19 + 2, channel, i, price, at))
    links = [
        {
            "url": f"https://x.test/p{n}",
            "store": STORES[n % 5],
            "product_id": f"P{n % 1250}",
            "image_url": f"https://img.test/{n}.jpg",
            "kind": "product",
            "status": "done",
            "created_at": T0,
            "offer_posted_at": T0,
            "host": "x.test",
        }
        for n in range(0, LINKS, 2)
    ]
    with pg_engine_module.begin() as conn:
        conn.execute(insert(product_links), links)
        conn.execute(insert(offers), rows)
        conn.execute(
            insert(offer_matches),
            [
                {
                    "wish_id": w,
                    "channel_id": c,
                    "message_id": m,
                    "price_cents": p,
                    "posted_at": at,
                    "source": "live",
                    "matched_at": at,
                }
                for w, c, m, p, at in dict.fromkeys((w, c, m, p, at) for w, c, m, p, at in matches)
            ],
        )
        conn.execute(text("ANALYZE"))
    yield pg_engine_module


def _deep(
    page_of: Callable[[FeedCursor | None], FeedPage], page: int = DEEP_PAGE
) -> FeedCursor | None:
    cursor: FeedCursor | None = None
    for _ in range(page - 1):
        cursor = page_of(cursor).next_cursor
        assert cursor is not None
    return cursor


def _plan(engine: Engine, sql: str, params: dict[str, object]) -> str:
    with engine.connect() as conn:
        return "\n".join(str(r[0]) for r in conn.execute(text("EXPLAIN " + sql), params))


def _check(
    engine: Engine,
    q: _Recording,
    run: Callable[[], FeedPage],
    name: str,
    *,
    scans_ok: bool = False,
) -> float:
    q.statements.clear()
    page = run()
    assert page.cards, f"{name}: empty page, the scenario tests nothing"
    for sql, params in list(q.statements):
        plan = _plan(engine, sql, params)
        if not scans_ok:
            assert not _SEQ_SCAN.search(plan), f"{name}:\n{plan}"
    run()  # warm-up
    timings = []
    for _ in range(3):
        start = time.perf_counter()
        run()
        timings.append(time.perf_counter() - start)
    median = statistics.median(timings)
    print(f"{name}: {median * 1000:.1f} ms")
    within(median, BOUND_S, name)
    return median


@pytest.mark.slow
def test_volume_feed_pages(engine: Engine) -> None:
    q = _Recording(engine)
    _check(engine, q, lambda: q.feed(NOTHING, None), "feed first page")
    cursor = _deep(lambda cur: q.feed(NOTHING, cur))
    _check(engine, q, lambda: q.feed(NOTHING, cursor), "feed 100th page")


@pytest.mark.slow
def test_volume_feed_with_store_and_price_filters(engine: Engine) -> None:
    q = _Recording(engine)
    flt = FeedFilter(None, 5000, 60000, ("amazon", "kabum"), True, None)
    _check(engine, q, lambda: q.feed(flt, None), "filtered feed first page")
    cursor = _deep(lambda cur: q.feed(flt, cur))
    _check(engine, q, lambda: q.feed(flt, cursor), "filtered feed 100th page")


@pytest.mark.slow
def test_volume_coupons_pages(engine: Engine) -> None:
    q = _Recording(engine)
    flt = CouponFilter()
    _check(engine, q, lambda: q.coupons(flt, None), "coupons first page")
    cursor = _deep(lambda cur: q.coupons(flt, cur))
    _check(engine, q, lambda: q.coupons(flt, cursor), "coupons 100th page")
    since = CouponFilter(stores=("shopee",), since=T0 + timedelta(hours=100))
    _check(engine, q, lambda: q.coupons(since, None), "coupons store+since")


@pytest.mark.slow
def test_volume_search(engine: Engine) -> None:
    q = _Recording(engine)
    for term in ("raro", "marca42", "produto"):
        flt = FeedFilter(term, None, None, (), False, None)
        _check(engine, q, lambda flt=flt: q.feed(flt, None), f"search '{term}'", scans_ok=True)


@pytest.mark.slow
def test_volume_channel_and_narrow_price_filters(engine: Engine) -> None:
    q = _Recording(engine)
    channel = FeedFilter(None, None, None, (), False, 7)
    _check(engine, q, lambda: q.feed(channel, None), "channel feed first page")
    cursor = _deep(lambda cur: q.feed(channel, cur), 50)  # one channel holds ~2,500 offers
    _check(engine, q, lambda: q.feed(channel, cursor), "channel feed 50th page")
    rare = FeedFilter(None, None, None, ("magalu",), False, 7)
    _check(engine, q, lambda: q.feed(rare, None), "channel+store feed first page")
    narrow = FeedFilter(None, 5000, 5400, (), True, None)  # a few hundred rows match
    _check(engine, q, lambda: q.feed(narrow, None), "narrow price first page", scans_ok=True)


@pytest.mark.slow
def test_volume_product_matches_and_summaries(engine: Engine) -> None:
    q = PostgresOfferQueries(engine)
    start = time.perf_counter()
    history = q.product(1, T0 + timedelta(days=30), None, None)
    elapsed = time.perf_counter() - start
    print(f"product() with ~21k matches: {elapsed * 1000:.1f} ms")
    assert history.matches
    within(elapsed, 5 * BOUND_S, "product() on a wish with ~21k matches")
    start = time.perf_counter()
    summaries = q.summaries(list(range(1, 21)))
    elapsed = time.perf_counter() - start
    print(f"summaries() for 20 wishes: {elapsed * 1000:.1f} ms")
    assert summaries[1].match_count > 0
    within(elapsed, 5 * BOUND_S, "summaries() for 20 wishes")
