"""`/offers`: the feed, its filters and the live count of new offers."""

from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from velkgram.offers.api.cards import card_out
from velkgram.offers.api.chart import price_chart_responsive
from velkgram.offers.api.cursor import encode_cursor, parse_cursor, render_cursor, require_cursor
from velkgram.offers.api.format import safe_href
from velkgram.offers.api.schemas import (
    ChannelOption,
    FeedOut,
    FiltersOut,
    InsightOut,
    NewCountOut,
    PricePointOut,
    ProductOut,
    ProductStatsOut,
    StoreOfferOut,
    StoreOption,
    StoreRowOut,
)
from velkgram.offers.domain.insight import PriceVerdict, price_insight
from velkgram.offers.domain.title import STORE_TITLES
from velkgram.offers.ports.queries import (
    NEWS_COUNT_CAP,
    CouponFilter,
    FeedCursor,
    FeedFilter,
    OfferCard,
    OfferQueries,
)
from velkgram.offers.services.product_page import product_series, store_summaries
from velkgram.shared.api_errors import ApiError
from velkgram.shared.api_ids import MAX_ID, parse_id
from velkgram.shared.db import Database
from velkgram.shared.ports import Clock

_ACTIVE_COUPON_HOURS = 24
_RANGES: dict[str, int | None] = {"30": 30, "90": 90, "all": None}
_OFFERS_SHOWN = 50
_SPARK_POINTS = 40
_VERDICTS: dict[PriceVerdict, Literal["below", "average", "above", "unknown"]] = {
    PriceVerdict.below: "below",
    PriceVerdict.average: "average",
    PriceVerdict.above: "above",
    PriceVerdict.unknown: "unknown",
}
MAX_PAGE = 100
DEFAULT_PAGE = 30


def build_offers_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    make_queries: Callable[[Database], OfferQueries],
    channel_names: Callable[[Database], dict[int, str]],
    clock: Clock,
    tz: ZoneInfo,
) -> APIRouter:
    router = APIRouter(tags=["offers"])

    def feed_filter(
        names: dict[int, str],
        q: str,
        min_cents: int | None,
        max_cents: int | None,
        stores: list[str],
        priced: bool,
        channel: str | None,
    ) -> FeedFilter:
        channel_id = parse_id(channel, signed=True)
        return FeedFilter(
            q=q.strip() or None,
            min_cents=min_cents,
            max_cents=max_cents,
            stores=tuple(dict.fromkeys(s for s in stores if s)),
            priced_only=priced,
            channel_id=channel_id if channel_id in names else None,
        )

    @router.get("/offers", response_model=FeedOut)
    def feed(
        conn: Annotated[Database, Depends(get_conn)],
        q: Annotated[str, Query(max_length=200)] = "",
        min_cents: Annotated[int | None, Query(alias="min", ge=0, le=MAX_ID)] = None,
        max_cents: Annotated[int | None, Query(alias="max", ge=0, le=MAX_ID)] = None,
        store: Annotated[list[str] | None, Query()] = None,
        priced: bool = False,
        channel: str | None = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
    ) -> FeedOut:
        names = channel_names(conn)
        flt = feed_filter(names, q, min_cents, max_cents, store or [], priced, channel)
        queries = make_queries(conn)
        after = parse_cursor(cursor)
        page = queries.feed(flt, after, limit)
        now = clock.now()
        counts = queries.coupon_counts(now, _ACTIVE_COUPON_HOURS)
        peers = queries.peers([(c.channel_id, c.message_id) for c in page.cards], now)
        items = [
            card_out(c, names, counts, peers.get((c.channel_id, c.message_id), ()))
            for c in page.cards
        ]
        return FeedOut(
            items=items,
            next_cursor=encode_cursor(page.next_cursor) if page.next_cursor and items else None,
            newest_cursor=_newest(page.cards, now) if after is None else None,
        )

    @router.get("/offers/new", response_model=NewCountOut)
    def feed_new(
        conn: Annotated[Database, Depends(get_conn)],
        since: str,
        q: Annotated[str, Query(max_length=200)] = "",
        min_cents: Annotated[int | None, Query(alias="min", ge=0, le=MAX_ID)] = None,
        max_cents: Annotated[int | None, Query(alias="max", ge=0, le=MAX_ID)] = None,
        store: Annotated[list[str] | None, Query()] = None,
        priced: bool = False,
        channel: str | None = None,
    ) -> NewCountOut:
        after = require_cursor(since, field="since")
        flt = feed_filter(
            channel_names(conn), q, min_cents, max_cents, store or [], priced, channel
        )
        count = make_queries(conn).count_feed_after(flt, after)
        return NewCountOut(count=count, capped=count >= NEWS_COUNT_CAP)

    @router.get("/offers/filters", response_model=FiltersOut)
    def filters(conn: Annotated[Database, Depends(get_conn)]) -> FiltersOut:
        names = channel_names(conn)
        return FiltersOut(
            stores=[
                StoreOption(key=s, name=STORE_TITLES.get(s, s))
                for s in make_queries(conn).stores_seen()
            ],
            channels=[
                ChannelOption(id=str(i), name=n)
                for i, n in sorted(names.items(), key=lambda kv: kv[1].casefold())
            ],
        )

    def product_id(raw: str) -> int:
        value = parse_id(raw, signed=True)
        if value is None:
            raise ApiError(404, "not_found", "Produto não encontrado")
        return value

    @router.get("/offers/{channel_id}/{message_id}", response_model=ProductOut)
    def product(
        channel_id: str,
        message_id: str,
        conn: Annotated[Database, Depends(get_conn)],
        range_key: Annotated[Literal["30", "90", "all"], Query(alias="range")] = "90",
    ) -> ProductOut:
        channel, message = product_id(channel_id), product_id(message_id)
        found = make_queries(conn).same_product(channel, message)
        if found is None:
            raise ApiError(404, "not_found", "Produto não encontrado")
        now = clock.now()
        series = product_series(found.offers, now, _RANGES[range_key])
        insight = price_insight(series.stats.last_cents, [p.price_cents for p in series.points])
        rows = store_summaries(found.offers)
        return ProductOut(
            channel_id=str(channel),
            message_id=str(message),
            title=found.title,
            store=found.store,
            range=range_key,
            stats=ProductStatsOut(
                lowest_cents=series.stats.lowest_cents,
                current_cents=series.stats.last_cents,
                offer_count=series.stats.match_count,
            ),
            insight=InsightOut(
                verdict=_VERDICTS[insight.verdict], average_cents=insight.average_cents
            ),
            points=[
                PricePointOut(at=p.posted_at, price_cents=p.price_cents) for p in series.points
            ],
            chart_svg=price_chart_responsive(series.points, None, tz),
            stores=[
                StoreRowOut(
                    store=r.store,
                    store_name=STORE_TITLES.get(r.store, r.store),
                    latest_cents=r.latest_cents,
                    lowest_cents=r.lowest_cents,
                    lowest_at=r.lowest_at,
                    offers=r.offers,
                    last_seen_at=r.last_seen_at,
                    history_cents=list(r.history_cents[-_SPARK_POINTS:]),
                    link=safe_href(r.link),
                    cheapest_now=r.cheapest_now,
                )
                for r in rows
            ],
            other_stores=len(rows) > 1 or (len(rows) == 1 and rows[0].store != found.store),
            offers=[
                StoreOfferOut(
                    store=o.store,
                    store_name=STORE_TITLES.get(o.store, o.store),
                    price_cents=o.price_cents,
                    at=o.posted_at,
                    link=safe_href(o.link),
                    channel_id=str(o.channel_id),
                    message_id=str(o.message_id),
                )
                for o in reversed(found.offers[-_OFFERS_SHOWN:])
            ],
        )

    def coupon_filter(
        queries: OfferQueries, now: datetime, q: str, stores: list[str], active: bool
    ) -> CouponFilter:
        known = queries.coupon_stores()
        query = q.strip()
        return CouponFilter(
            q=query or None,
            stores=tuple(dict.fromkeys(s for s in stores if s)),
            since=now - timedelta(hours=_ACTIVE_COUPON_HOURS) if active else None,
            q_stores=tuple(
                s for s in known if query and query.casefold() in STORE_TITLES.get(s, s).casefold()
            ),
        )

    @router.get("/coupons", response_model=FeedOut, tags=["coupons"])
    def coupons(
        conn: Annotated[Database, Depends(get_conn)],
        q: Annotated[str, Query(max_length=200)] = "",
        store: Annotated[list[str] | None, Query()] = None,
        active: bool = True,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
    ) -> FeedOut:
        queries = make_queries(conn)
        now = clock.now()
        after = parse_cursor(cursor)
        page = queries.coupons(coupon_filter(queries, now, q, store or [], active), after, limit)
        names = channel_names(conn)
        return FeedOut(
            items=[card_out(c, names, {}) for c in page.cards],
            next_cursor=encode_cursor(page.next_cursor)
            if page.next_cursor and page.cards
            else None,
            newest_cursor=_newest(page.cards, now) if after is None else None,
        )

    @router.get("/coupons/new", response_model=NewCountOut, tags=["coupons"])
    def coupons_new(
        conn: Annotated[Database, Depends(get_conn)],
        since: str,
        q: Annotated[str, Query(max_length=200)] = "",
        store: Annotated[list[str] | None, Query()] = None,
        active: bool = True,
    ) -> NewCountOut:
        after = require_cursor(since, field="since")
        queries = make_queries(conn)
        flt = coupon_filter(queries, clock.now(), q, store or [], active)
        count = queries.count_coupons_after(flt, after)
        return NewCountOut(count=count, capped=count >= NEWS_COUNT_CAP)

    @router.get("/coupons/filters", response_model=list[StoreOption], tags=["coupons"])
    def coupon_filters(conn: Annotated[Database, Depends(get_conn)]) -> list[StoreOption]:
        return [
            StoreOption(key=s, name=STORE_TITLES.get(s, s))
            for s in make_queries(conn).coupon_stores()
        ]

    return router


def _newest(cards: Sequence[OfferCard], now: datetime) -> str:
    """The cursor `/new` counts from: the newest card read, or "a minute ago" for an empty list."""
    return encode_cursor(_cursor_of(cards[0]) if cards else render_cursor(now))


def _cursor_of(card: OfferCard) -> FeedCursor:
    return FeedCursor(card.posted_at, card.channel_id, card.message_id)
