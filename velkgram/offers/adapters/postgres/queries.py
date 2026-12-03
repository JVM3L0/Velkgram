"""Postgres read queries for the offers feed, product history and summaries.

The SQL stays plain text with named parameters: these statements are joins, correlated
sub-selects and keyset comparisons that read better (and plan the same) as SQL than as a
builder chain. Every statement lives here, inside the adapter.
"""

import re
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Engine, Row, bindparam, select, text

from velkgram.offers.adapters.postgres.repository import (
    OFFER_COLUMNS,
    PostgresOfferRepository,
    decode_tiers,
    to_offer,
)
from velkgram.offers.adapters.postgres.tables import offers as offers_table
from velkgram.offers.domain.coupon_targets import applicable_tier
from velkgram.offers.domain.models import MatchSource, Offer, OfferKind
from velkgram.offers.domain.product_match import compatible, signature, specific_codes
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
    OfferCard,
    PricePoint,
    ProductHistory,
    SameProduct,
    StorePrice,
    WishSummary,
)

# Same-product matching: a code carried by more offers than this names a chip or a family, not a
# model (RTX5060 is on dozens of different cards), so it never links two offers.
RARE_MAX_OFFERS = 20
PEER_DAYS = 14
PEERS_SHOWN = 3

_MIN_DAYS_FOR_DAILY = 3  # fewer distinct days: plot every priced match
_MAX_POINTS = 200
_RECENT = 30
_MAX_SEARCH_TERMS = 32

_MATCH_JOIN = (
    "offer_matches m JOIN offers o ON o.channel_id = m.channel_id AND o.message_id = m.message_id"
)
_PL_JOIN = "LEFT JOIN product_links pl ON pl.url = o.main_link"
_COMPARABLE_MATCH = "m.price_cents IS NOT NULL AND o.comparable"

_FEED_FROM = "offers o LEFT JOIN product_links pl ON pl.url = o.main_link"
_OFFERS_FROM = "offers o"
_COLLAPSE = "interval '1 day'"  # 24 h window of the same-product collapse


def _not_repost(outer: str, inner: str) -> str:
    """The offer is not a repost of one still stored.

    Written as a bare NOT EXISTS (a NULL origin finds no row, so the offer passes): as a top-level
    condition Postgres plans it as an anti-join through the unique (channel_id, message_id)
    index. Wrapped in `origin IS NOT NULL AND EXISTS`, it hashed the whole offers table instead.
    """
    return (
        f"NOT EXISTS (SELECT 1 FROM offers {inner} "
        f"WHERE {inner}.channel_id = {outer}.origin_channel_id "
        f"AND {inner}.message_id = {outer}.origin_message_id)"
    )


_NOT_REPOST = _not_repost("o", "r")

# Hides `o` when a newer visible offer of the same product and price sits within 24 h.
# `pl.product_id IS NOT NULL` leads so unenriched rows short-circuit.
_NOT_SAME_PRODUCT = (
    "NOT (pl.product_id IS NOT NULL AND o.price_cents IS NOT NULL AND EXISTS ("
    "SELECT 1 FROM product_links px JOIN offers x ON x.main_link = px.url "
    "WHERE px.store = pl.store AND px.product_id = pl.product_id "
    "AND x.price_cents = o.price_cents AND x.kind = 'product' AND NOT x.deleted "
    f"AND {_not_repost('x', 'xr')} "
    "AND (x.posted_at, x.channel_id, x.message_id) > (o.posted_at, o.channel_id, o.message_id) "
    f"AND x.posted_at - o.posted_at <= {_COLLAPSE}))"
)

# Channels of the offers `o` hides (same product and price, older, within 24 h, visible).
_SEEN_CHANNELS = (
    "(SELECT string_agg(DISTINCT h.channel_id::text, ',') FROM product_links ph "
    "JOIN offers h ON h.main_link = ph.url "
    "WHERE pl.product_id IS NOT NULL AND o.price_cents IS NOT NULL "
    "AND ph.store = pl.store AND ph.product_id = pl.product_id "
    "AND h.price_cents = o.price_cents AND h.kind = 'product' AND NOT h.deleted "
    f"AND {_not_repost('h', 'hr')} "
    "AND (h.posted_at, h.channel_id, h.message_id) < (o.posted_at, o.channel_id, o.message_id) "
    f"AND o.posted_at - h.posted_at <= {_COLLAPSE}) AS seen_channels"
)
# Amazon serves product images by ASIN from its CDN, so the datacenter-blocked page scrape is not
# needed: a product with no scraped image falls back to that URL (the browser loads it).
_AMAZON_ASIN_IMAGE = (
    "'https://m.media-amazon.com/images/P/' || pl.product_id || '.01._SCLZZZZZZZ_.jpg'"
)
# The picture Telegram shows on the post, read from the channel's public web view.
_POST_IMAGE = (
    "(SELECT pi.url FROM post_images pi "
    "WHERE pi.channel_id = o.channel_id AND pi.message_id = o.message_id)"
)
# Order: the store's own image, the Telegram post's picture, then the Amazon ASIN image.
_IMAGE = (
    "COALESCE("
    "CASE WHEN pl.kind = 'product' AND pl.product_id IS NOT NULL THEN pl.image_url END, "
    f"{_POST_IMAGE}, "
    "CASE WHEN pl.kind = 'product' AND pl.product_id IS NOT NULL AND pl.store = 'amazon' "
    f"THEN {_AMAZON_ASIN_IMAGE} END) AS image_url"
    ", pl.store AS pl_store, pl.product_id AS pl_product_id, pl.kind AS pl_kind, "
    "pl.final_url AS pl_final_url"
)

_CARD_COLUMNS = (
    "o.channel_id, o.message_id, o.posted_at, o.title, o.price_cents, o.store, o.main_link, "
    "o.has_photo, o.sold_out, o.deleted, o.comparable, o.kind, o.coupons, o.coupon_discount, "
    "o.coupon_min_cents, o.coupon_scope, o.redeem_link, o.cart_link, o.coupon_tiers, o.text, "
    "(SELECT COUNT(*) FROM offers r WHERE r.origin_channel_id = o.channel_id "
    "AND r.origin_message_id = o.message_id) AS repost_count"
)

_RUNS = re.compile(r"[^\W_]+")


def ts_query(q: str) -> str | None:
    """A `to_tsquery` string for the `vg_simple` configuration, or None when nothing is left.

    Each whitespace-separated word becomes its alphanumeric runs joined as a phrase (`<->`), which
    is what the SQLite FTS5 query did with a quoted token; words are AND-ed, and only the last run
    of the last word matches by prefix. Letters and digits are all that reaches the query text.
    """
    words = [_RUNS.findall(w) for w in q.split()]
    words = [w for w in words if w][:_MAX_SEARCH_TERMS]
    if not words:
        return None
    parts = []
    for i, runs in enumerate(words):
        quoted = [f"'{r}'" for r in runs]
        if i == len(words) - 1:
            quoted[-1] += ":*"
        parts.append("(" + " <-> ".join(quoted) + ")")
    return " & ".join(parts)


class _Params:
    """Collects named bind parameters, standing in for positional `?` placeholders."""

    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def add(self, value: object) -> str:
        name = f"p{len(self.values)}"
        self.values[name] = value
        return f":{name}"

    def many(self, values: Sequence[object]) -> str:
        return ", ".join(self.add(v) for v in values)


def _other_product(p: _Params, dominant: tuple[str, str]) -> str:
    """A link whose product key differs from the dominant (store, product_id).

    Needs `product_links pl` joined; unkeyed links are never "other".
    """
    return (
        "(pl.store IS NOT NULL AND pl.product_id IS NOT NULL AND "
        f"(pl.store <> {p.add(dominant[0])} OR pl.product_id <> {p.add(dominant[1])}))"
    )


def _seen_channels(row: Row) -> tuple[int, ...]:
    own = int(row.channel_id)
    seen = row._mapping.get("seen_channels")
    if seen is None:
        return (own,)
    others = sorted({int(c) for c in str(seen).split(",")} - {own})
    return (own, *others)


def _card(row: Row) -> OfferCard:
    m = row._mapping
    return OfferCard(
        channel_id=int(row.channel_id),
        message_id=int(row.message_id),
        posted_at=row.posted_at,
        title=str(row.title),
        price_cents=row.price_cents,
        store=row.store,
        main_link=row.main_link,
        has_photo=row.has_photo,
        sold_out=row.sold_out,
        deleted=row.deleted,
        comparable=row.comparable,
        repost_count=int(row.repost_count),
        kind=OfferKind(row.kind),
        coupons=tuple(row.coupons) if row.coupons else (),
        coupon_discount=row.coupon_discount,
        coupon_min_cents=row.coupon_min_cents,
        coupon_scope=row.coupon_scope,
        redeem_link=row.redeem_link,
        cart_link=row.cart_link,
        text=row.text,
        coupon_tiers=decode_tiers(row.coupon_tiers),
        image_url=m.get("image_url"),
        product_url=(
            real_product_url(m["pl_store"], m["pl_product_id"], m["pl_kind"], m["pl_final_url"])
            if "pl_kind" in m and row.kind == OfferKind.product.value
            else None
        ),
        seen_channel_ids=_seen_channels(row),
    )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _cursor_of(card: OfferCard) -> FeedCursor:
    return FeedCursor(card.posted_at, card.channel_id, card.message_id)


def _row_price(r: Row) -> StorePrice:
    return StorePrice(
        store=str(r.store),
        price_cents=int(r.price_cents),
        posted_at=r.posted_at,
        channel_id=int(r.channel_id),
        message_id=int(r.message_id),
        title=str(r.title),
        link=r.main_link,
    )


_OFFER_PRICE_COLUMNS = (
    "o.channel_id, o.message_id, o.posted_at, o.title, o.price_cents, o.store, o.main_link"
)


class PostgresOfferQueries:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._repo = PostgresOfferRepository(engine)

    def _rows(self, sql: str, params: dict[str, object] | None = None) -> list[Row]:
        with self._engine.connect() as conn:
            return list(conn.execute(text(sql), params or {}))

    # --- filters ---------------------------------------------------------------------------

    @staticmethod
    def _feed_where(f: FeedFilter, p: _Params) -> tuple[list[str], bool]:
        where = [_NOT_REPOST, "o.kind = 'product'"]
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
            where.append(_NOT_SAME_PRODUCT)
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
    def _coupon_where(f: CouponFilter, p: _Params) -> list[str]:
        where = ["o.kind = 'coupon'", "NOT o.deleted", _NOT_REPOST]
        if f.since is not None:
            where.append(f"o.posted_at >= {p.add(f.since)}")
        if f.stores:
            where.append(f"o.store IN ({p.many(f.stores)})")
        if f.q:
            like = p.add("%" + _escape_like(f.q) + "%")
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
        p: _Params,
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
        cards = tuple(_card(r) for r in rows[:limit])
        more = len(rows) > limit
        return FeedPage(cards, _cursor_of(cards[-1]) if more and cards else None)

    def _count_after(
        self, from_clause: str, where: list[str], p: _Params, since: FeedCursor
    ) -> int:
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
        p = _Params()
        where, collapse = self._feed_where(f, p)
        columns = f"{_CARD_COLUMNS}, {_IMAGE}" + (f", {_SEEN_CHANNELS}" if collapse else "")
        return self._page(_FEED_FROM, columns, where, p, cursor, limit)

    def coupons(self, f: CouponFilter, cursor: FeedCursor | None, limit: int = 30) -> FeedPage:
        p = _Params()
        return self._page(_OFFERS_FROM, _CARD_COLUMNS, self._coupon_where(f, p), p, cursor, limit)

    def count_feed_after(self, f: FeedFilter, since: FeedCursor) -> int:
        p = _Params()
        where, _ = self._feed_where(f, p)
        return self._count_after(_FEED_FROM, where, p, since)

    def count_coupons_after(self, f: CouponFilter, since: FeedCursor) -> int:
        p = _Params()
        return self._count_after(_OFFERS_FROM, self._coupon_where(f, p), p, since)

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
            f"AND o.store IS NOT NULL AND {_NOT_REPOST} ORDER BY o.store"
        )
        return [str(r[0]) for r in rows]

    def coupon_counts(self, now: datetime, hours: int = 24) -> dict[str, int]:
        rows = self._rows(
            "SELECT o.store, COUNT(*) FROM offers o WHERE o.kind = 'coupon' AND NOT o.deleted "
            f"AND o.posted_at >= :since AND o.store IS NOT NULL AND {_NOT_REPOST} "
            "GROUP BY o.store",
            {"since": now - timedelta(hours=hours)},
        )
        return {str(r[0]): int(r[1]) for r in rows}

    # --- same product across stores --------------------------------------------------------

    def _code_frequencies(self, codes: Sequence[str]) -> dict[str, int]:
        if not codes:
            return {}
        stmt = text(
            "SELECT c.code, COUNT(DISTINCT o.store || '|' || lower(o.title)) FROM offer_codes c "
            "JOIN offers o ON o.channel_id = c.channel_id AND o.message_id = c.message_id "
            "WHERE c.code IN :codes AND o.kind = 'product' AND NOT o.deleted "
            "AND o.store IS NOT NULL GROUP BY c.code"
        ).bindparams(bindparam("codes", expanding=True))
        with self._engine.connect() as conn:
            return {str(r[0]): int(r[1]) for r in conn.execute(stmt, {"codes": list(codes)})}

    def _linked(self, base: Offer, since: datetime | None) -> list[StorePrice]:
        """Priced offers of the same product (any store, the base itself included), oldest first.

        Candidates share a rare model code with the base; the title vetoes (brand, capacity, size,
        kit, variant code) then drop what is provably another product.
        """
        return self._linked_many([base], since)[(base.channel_id, base.message_id)]

    def _linked_many(
        self, bases: Sequence[Offer], since: datetime | None
    ) -> dict[tuple[int, int], list[StorePrice]]:
        """`_linked` for many offers in four statements, whatever their number.

        One statement per offer made a page of cards cost 80+ round trips, which a database
        one network hop away turns into hundreds of milliseconds.
        """
        sigs = {(b.channel_id, b.message_id): signature(b.title) for b in bases}
        frequency = self._code_frequencies(sorted({c for s in sigs.values() for c in s.codes}))
        rare = {
            key: [c for c in sorted(sig.codes) if 0 < frequency.get(c, 0) <= RARE_MAX_OFFERS]
            for key, sig in sigs.items()
        }
        by_code = self._offers_by_code(sorted({c for codes in rare.values() for c in codes}), since)
        by_link = self._offers_by_link(sorted({b.main_link for b in bases if b.main_link}), since)
        candidate_sigs: dict[str, Any] = {}  # the same candidate meets many bases: parse once
        out: dict[tuple[int, int], list[StorePrice]] = {}
        for base in bases:
            key = (base.channel_id, base.message_id)
            sig = sigs[key]
            found: dict[tuple[int, int], StorePrice] = {}
            for code in rare[key]:
                for o in by_code.get(code, ()):
                    other = candidate_sigs.get(o.title)
                    if other is None:
                        other = candidate_sigs[o.title] = signature(o.title)
                    if compatible(sig, other) and specific_codes(
                        sig, other, frequency, RARE_MAX_OFFERS
                    ):
                        found.setdefault((o.channel_id, o.message_id), o)
            for o in by_link.get(base.main_link or "", ()):
                found.setdefault((o.channel_id, o.message_id), o)
            own = self._as_store_price(base)
            if own is not None and (since is None or base.posted_at >= since):
                found.setdefault(key, own)
            out[key] = sorted(
                found.values(), key=lambda o: (o.posted_at, o.channel_id, o.message_id)
            )
        return out

    @staticmethod
    def _as_store_price(o: Offer) -> StorePrice | None:
        if o.price_cents is None or o.store is None or o.deleted or o.kind is not OfferKind.product:
            return None
        return StorePrice(
            o.store, o.price_cents, o.posted_at, o.channel_id, o.message_id, o.title, o.main_link
        )

    def _offers_by_link(
        self, urls: Sequence[str], since: datetime | None
    ) -> dict[str, list[StorePrice]]:
        """Offers whose link the enricher resolved to the same product id in the same store."""
        if not urls:
            return {}
        window = "AND o.posted_at >= :since " if since is not None else ""
        stmt = text(
            f"SELECT DISTINCT me.url AS src, {_OFFER_PRICE_COLUMNS} FROM product_links me "
            "JOIN product_links p ON p.store = me.store AND p.product_id = me.product_id "
            "AND p.kind = 'product' "
            "JOIN offers o ON o.main_link = p.url "
            "WHERE me.url IN :urls AND me.kind = 'product' AND me.product_id IS NOT NULL "
            "AND o.kind = 'product' AND NOT o.deleted AND o.price_cents IS NOT NULL "
            f"AND o.store IS NOT NULL AND o.origin_message_id IS NULL {window}"
        ).bindparams(bindparam("urls", expanding=True))
        params: dict[str, object] = {"urls": list(urls)}
        if since is not None:
            params["since"] = since
        grouped: dict[str, list[StorePrice]] = {}
        with self._engine.connect() as conn:
            for r in conn.execute(stmt, params):
                grouped.setdefault(str(r.src), []).append(_row_price(r))
        return grouped

    def _offers_by_code(
        self, codes: Sequence[str], since: datetime | None
    ) -> dict[str, list[StorePrice]]:
        """Offers carrying each of `codes`, keyed by code."""
        if not codes:
            return {}
        window = "AND o.posted_at >= :since " if since is not None else ""
        stmt = text(
            f"SELECT DISTINCT c.code AS code, {_OFFER_PRICE_COLUMNS} FROM offer_codes c "
            "JOIN offers o ON o.channel_id = c.channel_id AND o.message_id = c.message_id "
            "WHERE c.code IN :codes AND o.kind = 'product' AND NOT o.deleted "
            "AND o.price_cents IS NOT NULL AND o.store IS NOT NULL "
            f"AND o.origin_message_id IS NULL {window}"
        ).bindparams(bindparam("codes", expanding=True))
        params: dict[str, object] = {"codes": list(codes)}
        if since is not None:
            params["since"] = since
        grouped: dict[str, list[StorePrice]] = {}
        with self._engine.connect() as conn:
            for r in conn.execute(stmt, params):
                grouped.setdefault(str(r.code), []).append(_row_price(r))
        return grouped

    def peers(
        self, keys: Sequence[tuple[int, int]], now: datetime
    ) -> dict[tuple[int, int], tuple[StorePrice, ...]]:
        since = now - timedelta(days=PEER_DAYS)
        bases = {
            (o.channel_id, o.message_id): o
            for o in self._repo.get_many(keys)
            if o.kind is OfferKind.product and o.store is not None
        }
        linked = self._linked_many(list(bases.values()), since)
        out: dict[tuple[int, int], tuple[StorePrice, ...]] = {}
        for key in keys:
            base = bases.get(key)
            if base is None:
                continue
            latest: dict[str, StorePrice] = {}
            for offer in linked[key]:  # oldest first: a newer price replaces
                if offer.store != base.store:
                    latest[offer.store] = offer
            if latest:
                ranked = sorted(latest.values(), key=lambda o: (o.price_cents, o.store))
                out[key] = tuple(ranked[:PEERS_SHOWN])
        return out

    def same_product(self, channel_id: int, message_id: int) -> SameProduct | None:
        base = self._repo.get(channel_id, message_id)
        if base is None or base.kind is not OfferKind.product:
            return None
        return SameProduct(base.title, base.store, tuple(self._linked(base, None)))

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
        p = _Params()
        where = f"{_COMPARABLE_MATCH} AND m.wish_id = {p.add(wish_id)}"
        join = _MATCH_JOIN
        if dominant is not None:
            join = f"{_MATCH_JOIN} {_PL_JOIN}"
            where += f" AND NOT {_other_product(p, dominant)}"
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
        p = _Params()
        other = (
            "false"
            if dominant is None
            else f"CASE WHEN {_other_product(p, dominant)} THEN true ELSE false END"
        )
        where = f"m.wish_id = {p.add(wish_id)}"
        if cursor is not None:
            where += (
                " AND (m.posted_at, m.channel_id, m.message_id) < "
                f"({p.add(cursor.posted_at)}, {p.add(cursor.channel_id)}, "
                f"{p.add(cursor.message_id)})"
            )
        rows = self._rows(
            f"SELECT {_CARD_COLUMNS}, {_IMAGE}, m.source AS source, "
            f"m.price_cents AS matched_price, {other} AS other_product "
            f"FROM {_MATCH_JOIN} {_PL_JOIN} "
            f"WHERE {where} ORDER BY m.posted_at DESC, m.channel_id DESC, m.message_id DESC "
            f"LIMIT {p.add(limit + 1)}",
            p.values,
        )
        cards = tuple(
            MatchCard(_card(r), MatchSource(r.source), r.matched_price, bool(r.other_product))
            for r in rows[:limit]
        )
        more = len(rows) > limit and bool(cards)
        return cards, (_cursor_of(cards[-1].card) if more else None)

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
            p = _Params()
            other = "" if dominant is None else f"AND NOT {_other_product(p, dominant)} "
            rows = self._rows(
                f"SELECT m.price_cents FROM {_MATCH_JOIN} {_PL_JOIN} "
                f"WHERE m.wish_id = {p.add(wid)} AND {_COMPARABLE_MATCH} {other}"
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
        p = _Params()
        # Row values keep the lookup to one statement whatever the page size.
        values = ", ".join(
            f"(CAST({p.add(c)} AS bigint), CAST({p.add(m)} AS bigint))" for c, m in pairs
        )
        rows = self._rows(
            "SELECT o.channel_id, o.message_id, pl.store, pl.product_id, pl.kind, pl.final_url "
            f"FROM offers o {_PL_JOIN} "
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
