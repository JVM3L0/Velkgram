"""Postgres read queries for the offers feed, product history and summaries.

Every statement lives here or in `same_product.py`, inside the adapter; the shared SQL fragments
are in `query_sql.py`.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import Engine, Row, bindparam, select, text

from velkgram.offers.adapters.postgres.query_sql import (
    CARD_COLUMNS,
    COMPARABLE_MATCH,
    FEED_FROM,
    IMAGE,
    MATCH_JOIN,
    NOT_REPOST,
    NOT_SAME_PRODUCT,
    OFFERS_FROM,
    PL_JOIN,
    SEEN_CHANNELS,
    Params,
    card,
    cursor_of,
    escape_like,
    other_product,
    ts_query,
)
from velkgram.offers.adapters.postgres.repository import (
    OFFER_COLUMNS,
    PostgresOfferRepository,
    to_offer,
)
from velkgram.offers.adapters.postgres.same_product import SameProductQueries
from velkgram.offers.adapters.postgres.tables import offers as offers_table
from velkgram.offers.domain.coupon_targets import applicable_tier
from velkgram.offers.domain.models import MatchSource
from velkgram.offers.domain.product_url import real_product_url
from velkgram.offers.domain.stats import product_stats
from velkgram.offers.ports.queries import (
    NEWS_COUNT_CAP,
    ActiveCouponView,
    CouponFilter,
    FeedCursor,
    FeedFilter,
    FeedPage,
    MatchCard,
    PricePoint,
    ProductHistory,
    WishSummary,
)

_MIN_DAYS_FOR_DAILY = 3  # fewer distinct days: plot every priced match
_MAX_POINTS = 200
_RECENT = 30


class PostgresOfferQueries(SameProductQueries):
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._repo = PostgresOfferRepository(engine)

    def _rows(self, sql: str, params: dict[str, object] | None = None) -> list[Row]:
        with self._engine.connect() as conn:
            return list(conn.execute(text(sql), params or {}))

    # --- filters ---------------------------------------------------------------------------

    @staticmethod
    def _feed_where(f: FeedFilter, p: Params) -> tuple[list[str], bool]:
        where = [NOT_REPOST, "o.kind = 'product'"]
        match = ts_query(f.q) if f.q is not None else None
        unfiltered = (
            match is None
            and f.min_cents is None
            and f.max_cents is None
            and not f.stores
            and not f.priced_only
            and f.channel_id is None
        )
        if unfiltered:
            where.append(NOT_SAME_PRODUCT)
        if match is not None:
            where.append(f"o.search @@ to_tsquery('vg_simple', {p.add(match)})")
        if f.min_cents is not None:
            where.append(f"o.price_cents >= {p.add(f.min_cents)}")
        if f.max_cents is not None:
            where.append(f"o.price_cents <= {p.add(f.max_cents)}")
        if f.stores:
            where.append(f"o.store IN ({p.many(f.stores)})")
        if f.priced_only:
            where.append("o.price_cents IS NOT NULL")
        if f.channel_id is not None:
            where.append(f"o.channel_id = {p.add(f.channel_id)}")
        return where, unfiltered

    @staticmethod
    def _coupon_where(f: CouponFilter, p: Params) -> list[str]:
        where = ["o.kind = 'coupon'", "NOT o.deleted", NOT_REPOST]
        if f.since is not None:
            where.append(f"o.posted_at >= {p.add(f.since)}")
        if f.stores:
            where.append(f"o.store IN ({p.many(f.stores)})")
        if f.q:
            like = p.add("%" + escape_like(f.q) + "%")
            clauses = [f"o.{col} ILIKE {like} ESCAPE '\\'" for col in ("title", "store")]
            # `coupons` is a JSON array: match its elements, never the brackets or quotes.
            clauses.append(
                "EXISTS (SELECT 1 FROM jsonb_array_elements_text(CASE WHEN "
                "jsonb_typeof(o.coupons) = 'array' THEN o.coupons ELSE '[]'::jsonb END) AS e(v) "
                f"WHERE e.v ILIKE {like} ESCAPE '\\')"
            )
            if f.q_stores:
                clauses.append(f"o.store IN ({p.many(f.q_stores)})")
            where.append(f"({' OR '.join(clauses)})")
        return where

    # --- paging ----------------------------------------------------------------------------

    def _page(
        self,
        from_clause: str,
        columns: str,
        where: list[str],
        p: Params,
        cursor: FeedCursor | None,
        limit: int,
    ) -> FeedPage:
        if cursor is not None:
            where = [
                *where,
                "(o.posted_at, o.channel_id, o.message_id) < "
                f"({p.add(cursor.posted_at)}, {p.add(cursor.channel_id)}, "
                f"{p.add(cursor.message_id)})",
            ]
        rows = self._rows(
            f"SELECT {columns} FROM {from_clause} WHERE {' AND '.join(where)} "
            "ORDER BY o.posted_at DESC, o.channel_id DESC, o.message_id DESC "
            f"LIMIT {p.add(limit + 1)}",
            p.values,
        )
        cards = tuple(card(r) for r in rows[:limit])
        more = len(rows) > limit
        return FeedPage(cards, cursor_of(cards[-1]) if more and cards else None)

    def _count_after(self, from_clause: str, where: list[str], p: Params, since: FeedCursor) -> int:
        # Capped: a stale cursor must not walk the whole feed on every pill poll.
        rows = self._rows(
            f"SELECT COUNT(*) FROM (SELECT 1 FROM {from_clause} WHERE {' AND '.join(where)} "
            "AND (o.posted_at, o.channel_id, o.message_id) > "
            f"({p.add(since.posted_at)}, {p.add(since.channel_id)}, {p.add(since.message_id)}) "
            f"LIMIT {p.add(NEWS_COUNT_CAP)}) capped",
            p.values,
        )
        return int(rows[0][0])

    def feed(self, f: FeedFilter, cursor: FeedCursor | None, limit: int = 30) -> FeedPage:
        p = Params()
        where, collapse = self._feed_where(f, p)
        columns = f"{CARD_COLUMNS}, {IMAGE}" + (f", {SEEN_CHANNELS}" if collapse else "")
        return self._page(FEED_FROM, columns, where, p, cursor, limit)

    def coupons(self, f: CouponFilter, cursor: FeedCursor | None, limit: int = 30) -> FeedPage:
        p = Params()
        return self._page(OFFERS_FROM, CARD_COLUMNS, self._coupon_where(f, p), p, cursor, limit)

    def count_feed_after(self, f: FeedFilter, since: FeedCursor) -> int:
        p = Params()
        where, _ = self._feed_where(f, p)
        return self._count_after(FEED_FROM, where, p, since)

    def count_coupons_after(self, f: CouponFilter, since: FeedCursor) -> int:
        p = Params()
        return self._count_after(OFFERS_FROM, self._coupon_where(f, p), p, since)

    # --- coupons ---------------------------------------------------------------------------

    def active_coupons(
        self,
        store: str,
        since: datetime,
        price_cents: int | None,
        exclude: tuple[int, int] | None,
        limit: int = 3,
    ) -> list[ActiveCouponView]:
        # Served by idx_offers_store_kind_feed; no LIMIT, because the price filter runs in Python.
        o = offers_table.c
        stmt = (
            select(*OFFER_COLUMNS)
            .where(
                o.store == store,
                o.kind == "coupon",
                o.posted_at >= since,
                o.deleted.is_(False),
                o.sold_out.is_(False),
            )
            .order_by(o.posted_at.desc(), o.channel_id.desc(), o.message_id.desc())
        )
        with self._engine.connect() as conn:
            rows = list(conn.execute(stmt))
        views: list[ActiveCouponView] = []
        for row in rows:
            c = to_offer(row)
            if (c.channel_id, c.message_id) == exclude or not c.coupons:
                continue
            discount, min_cents, codes = c.coupon_discount or "", c.coupon_min_cents, c.coupons
            cap_cents: int | None = None
            if price_cents is not None:
                tier = applicable_tier(c.coupon_tiers, min_cents, discount, codes, price_cents)
                if tier is None:
                    continue
                discount, min_cents, codes = tier.discount, tier.min_cents, tier.codes
                cap_cents = tier.cap_cents
            views.append(
                ActiveCouponView(
                    c.channel_id, c.message_id, c.posted_at, discount, min_cents, codes, cap_cents
                )
            )
            if len(views) >= limit:
                break
        return views

    def coupon_stores(self) -> list[str]:
        rows = self._rows(
            "SELECT DISTINCT o.store FROM offers o WHERE o.kind = 'coupon' AND NOT o.deleted "
            f"AND o.store IS NOT NULL AND {NOT_REPOST} ORDER BY o.store"
        )
        return [str(r[0]) for r in rows]

    def coupon_counts(self, now: datetime, hours: int = 24) -> dict[str, int]:
        rows = self._rows(
            "SELECT o.store, COUNT(*) FROM offers o WHERE o.kind = 'coupon' AND NOT o.deleted "
            f"AND o.posted_at >= :since AND o.store IS NOT NULL AND {NOT_REPOST} "
            "GROUP BY o.store",
            {"since": now - timedelta(hours=hours)},
        )
        return {str(r[0]): int(r[1]) for r in rows}

    # --- product history -------------------------------------------------------------------

    def product(
        self,
        wish_id: int,
        now: datetime,
        range_days: int | None,
        cursor: FeedCursor | None,
        limit: int = 30,
    ) -> ProductHistory:
        dominant = self._repo.dominant_key(wish_id)
        stats = product_stats(self._repo.priced_points(wish_id, dominant=dominant), now)
        since = None if range_days is None else now - timedelta(days=range_days)
        matches, next_cursor = self.matches_page(wish_id, cursor, limit, dominant=dominant)
        return ProductHistory(
            stats=stats,
            points=self._points(wish_id, since, dominant=dominant),
            matches=matches,
            next_cursor=next_cursor,
            retro=self._repo.get_retro_run(wish_id),
        )

    def _points(
        self, wish_id: int, since: datetime | None, dominant: tuple[str, str] | None = None
    ) -> tuple[PricePoint, ...]:
        p = Params()
        where = f"{COMPARABLE_MATCH} AND m.wish_id = {p.add(wish_id)}"
        join = MATCH_JOIN
        if dominant is not None:
            join = f"{MATCH_JOIN} {PL_JOIN}"
            where += f" AND NOT {other_product(p, dominant)}"
        if since is not None:
            where += f" AND m.posted_at >= {p.add(since)}"
        # One pass per-day first; only the rare few-days case needs the raw rows as well.
        rows = self._rows(
            "SELECT (m.posted_at AT TIME ZONE 'UTC')::date AS day, MIN(m.price_cents) AS low "
            f"FROM {join} WHERE {where} GROUP BY day ORDER BY day",
            p.values,
        )
        if len(rows) < _MIN_DAYS_FOR_DAILY:
            raw = self._rows(
                f"SELECT m.posted_at, m.price_cents FROM {join} WHERE {where} "
                "ORDER BY m.posted_at, m.channel_id, m.message_id",
                p.values,
            )
            return tuple(PricePoint(r.posted_at, int(r.price_cents)) for r in raw)
        # A bucket is a UTC date: park it at noon so it keeps its date in any zone from -12 to +11.
        days = [(_noon(r.day), int(r.low)) for r in rows]
        if len(days) > _MAX_POINTS:
            n = len(days)
            buckets = [
                days[i * n // _MAX_POINTS : (i + 1) * n // _MAX_POINTS] for i in range(_MAX_POINTS)
            ]
            days = [(b[-1][0], min(price for _, price in b)) for b in buckets]
        return tuple(PricePoint(d, price) for d, price in days)

    def matches_page(
        self,
        wish_id: int,
        cursor: FeedCursor | None,
        limit: int = 30,
        dominant: tuple[str, str] | None = None,
    ) -> tuple[tuple[MatchCard, ...], FeedCursor | None]:
        p = Params()
        other = (
            "false"
            if dominant is None
            else f"CASE WHEN {other_product(p, dominant)} THEN true ELSE false END"
        )
        where = f"m.wish_id = {p.add(wish_id)}"
        if cursor is not None:
            where += (
                " AND (m.posted_at, m.channel_id, m.message_id) < "
                f"({p.add(cursor.posted_at)}, {p.add(cursor.channel_id)}, "
                f"{p.add(cursor.message_id)})"
            )
        rows = self._rows(
            f"SELECT {CARD_COLUMNS}, {IMAGE}, m.source AS source, "
            f"m.price_cents AS matched_price, {other} AS other_product "
            f"FROM {MATCH_JOIN} {PL_JOIN} "
            f"WHERE {where} ORDER BY m.posted_at DESC, m.channel_id DESC, m.message_id DESC "
            f"LIMIT {p.add(limit + 1)}",
            p.values,
        )
        cards = tuple(
            MatchCard(card(r), MatchSource(r.source), r.matched_price, bool(r.other_product))
            for r in rows[:limit]
        )
        more = len(rows) > limit and bool(cards)
        return cards, (cursor_of(cards[-1].card) if more else None)

    def summaries(self, wish_ids: Sequence[int]) -> dict[int, WishSummary]:
        ids = list(wish_ids)
        counts: dict[int, int] = {}
        if ids:
            stmt = text(
                "SELECT wish_id, COUNT(*) FROM offer_matches WHERE wish_id IN :ids GROUP BY wish_id"
            ).bindparams(bindparam("ids", expanding=True))
            with self._engine.connect() as conn:
                counts = {int(r[0]): int(r[1]) for r in conn.execute(stmt, {"ids": ids})}
        dominants = self._repo.dominant_keys(ids)
        out: dict[int, WishSummary] = {}
        for wid in ids:
            dominant = dominants[wid]
            p = Params()
            other = "" if dominant is None else f"AND NOT {other_product(p, dominant)} "
            rows = self._rows(
                f"SELECT m.price_cents FROM {MATCH_JOIN} {PL_JOIN} "
                f"WHERE m.wish_id = {p.add(wid)} AND {COMPARABLE_MATCH} {other}"
                "ORDER BY m.posted_at DESC, m.channel_id DESC, m.message_id DESC "
                f"LIMIT {p.add(_RECENT)}",
                p.values,
            )
            recent = tuple(int(r[0]) for r in reversed(rows))
            out[wid] = WishSummary(recent[-1] if recent else None, counts.get(wid, 0), recent)
        return out

    def product_links(self, pairs: Sequence[tuple[int, int]]) -> dict[tuple[int, int], str]:
        if not pairs:
            return {}
        p = Params()
        # Row values keep the lookup to one statement whatever the page size.
        values = ", ".join(
            f"(CAST({p.add(c)} AS bigint), CAST({p.add(m)} AS bigint))" for c, m in pairs
        )
        rows = self._rows(
            "SELECT o.channel_id, o.message_id, pl.store, pl.product_id, pl.kind, pl.final_url "
            f"FROM offers o {PL_JOIN} "
            f"WHERE (o.channel_id, o.message_id) IN (VALUES {values})",
            p.values,
        )
        found: dict[tuple[int, int], str] = {}
        for r in rows:
            url = real_product_url(r.store, r.product_id, r.kind, r.final_url)
            if url is not None:
                found[(int(r.channel_id), int(r.message_id))] = url
        return found

    def stores_seen(self) -> list[str]:
        rows = self._rows(
            "SELECT DISTINCT store FROM offers WHERE store IS NOT NULL ORDER BY store"
        )
        return [str(r[0]) for r in rows]


def _noon(day: date) -> datetime:
    return datetime.combine(day, time(12), tzinfo=UTC)
