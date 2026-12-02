"""SQLite read queries for the offers feed, product history and summaries."""

import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from velkgram.offers.adapters.sqlite.repository import (
    OTHER_PRODUCT_SQL,
    SqliteOfferRepository,
    decode_tiers,
    from_iso,
    to_iso,
    to_offer,
)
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

_MATCH_JOIN = (
    "offer_matches m JOIN offers o ON o.channel_id = m.channel_id AND o.message_id = m.message_id"
)
_PL_JOIN = "LEFT JOIN product_links pl ON pl.url = o.main_link"
_COMPARABLE_MATCH = "m.price_cents IS NOT NULL AND o.comparable = 1"

_FEED_FROM = "offers o LEFT JOIN product_links pl ON pl.url = o.main_link"
_OFFERS_FROM = "offers o"
_COLLAPSE_DAYS = 1.0  # 24 h window of the same-product collapse (julianday is in days)


def _not_repost(outer: str, inner: str) -> str:
    return (
        f"NOT ({outer}.origin_channel_id IS NOT NULL AND EXISTS ("
        f"SELECT 1 FROM offers {inner} WHERE {inner}.channel_id = {outer}.origin_channel_id "
        f"AND {inner}.message_id = {outer}.origin_message_id))"
    )


_NOT_REPOST = _not_repost("o", "r")

# Hides `o` when a newer visible offer of the same product and price sits within 24 h.
# `pl.product_id IS NOT NULL` leads so unenriched rows short-circuit.
_NOT_SAME_PRODUCT = (
    "NOT (pl.product_id IS NOT NULL AND o.price_cents IS NOT NULL AND EXISTS ("
    "SELECT 1 FROM product_links px "
    "CROSS JOIN offers x INDEXED BY idx_offers_main_link ON x.main_link = px.url "
    "WHERE px.store = pl.store AND px.product_id = pl.product_id "
    "AND x.price_cents = o.price_cents AND x.kind = 'product' AND x.deleted = 0 "
    f"AND {_not_repost('x', 'xr')} "
    "AND (x.posted_at, x.channel_id, x.message_id) > (o.posted_at, o.channel_id, o.message_id) "
    f"AND julianday(x.posted_at) - julianday(o.posted_at) <= {_COLLAPSE_DAYS}))"
)

# Channels of the offers `o` hides (same product and price, older, within 24 h, visible).
_SEEN_CHANNELS = (
    "(SELECT GROUP_CONCAT(DISTINCT h.channel_id) FROM product_links ph "
    "CROSS JOIN offers h INDEXED BY idx_offers_main_link ON h.main_link = ph.url "
    "WHERE pl.product_id IS NOT NULL AND o.price_cents IS NOT NULL "
    "AND ph.store = pl.store AND ph.product_id = pl.product_id "
    "AND h.price_cents = o.price_cents AND h.kind = 'product' AND h.deleted = 0 "
    f"AND {_not_repost('h', 'hr')} "
    "AND (h.posted_at, h.channel_id, h.message_id) < (o.posted_at, o.channel_id, o.message_id) "
    f"AND julianday(o.posted_at) - julianday(h.posted_at) <= {_COLLAPSE_DAYS}) AS seen_channels"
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


def fts_query(q: str) -> str | None:
    """Quote every token (no FTS syntax from the user) and prefix-match the last one."""
    tokens = [t for t in q.split() if any(ch.isalnum() for ch in t)]
    if not tokens:
        return None
    quoted = ['"' + t.replace('"', '""') + '"' for t in tokens]
    quoted[-1] += "*"
    return " ".join(quoted)


def _seen_channels(row: sqlite3.Row, keys: set[str]) -> tuple[int, ...]:
    own = int(row["channel_id"])
    if "seen_channels" not in keys or row["seen_channels"] is None:
        return (own,)
    others = sorted({int(c) for c in str(row["seen_channels"]).split(",")} - {own})
    return (own, *others)


def _card(row: sqlite3.Row) -> OfferCard:
    keys = set(row.keys())
    return OfferCard(
        channel_id=int(row["channel_id"]),
        message_id=int(row["message_id"]),
        posted_at=from_iso(row["posted_at"]),
        title=str(row["title"]),
        price_cents=None if row["price_cents"] is None else int(row["price_cents"]),
        store=row["store"],
        main_link=row["main_link"],
        has_photo=bool(row["has_photo"]),
        sold_out=bool(row["sold_out"]),
        deleted=bool(row["deleted"]),
        comparable=bool(row["comparable"]),
        repost_count=int(row["repost_count"]),
        kind=OfferKind(row["kind"]),
        coupons=tuple(json.loads(row["coupons"])) if row["coupons"] else (),
        coupon_discount=row["coupon_discount"],
        coupon_min_cents=(
            None if row["coupon_min_cents"] is None else int(row["coupon_min_cents"])
        ),
        coupon_scope=row["coupon_scope"],
        redeem_link=row["redeem_link"],
        cart_link=row["cart_link"],
        text=row["text"],
        coupon_tiers=decode_tiers(row["coupon_tiers"]),
        image_url=row["image_url"] if "image_url" in keys else None,
        product_url=(
            real_product_url(
                row["pl_store"], row["pl_product_id"], row["pl_kind"], row["pl_final_url"]
            )
            if "pl_kind" in keys and row["kind"] == OfferKind.product.value
            else None
        ),
        seen_channel_ids=_seen_channels(row, keys),
    )


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _cursor_of(card: OfferCard) -> FeedCursor:
    return FeedCursor(card.posted_at, card.channel_id, card.message_id)


def store_product_sql(windowed: bool) -> str:
    """Offers whose link was resolved to the same product id in the same store.

    CROSS JOIN pins the order me -> p -> o, and INDEXED BY keeps the planner from walking the
    recent-window index of `offers` for every link (a scan per card, ~10 ms with a few thousand
    offers): `offers` is reached through `idx_offers_main_link` instead.
    """
    window = "AND o.posted_at >= ? " if windowed else ""
    return (
        "SELECT o.channel_id, o.message_id, o.posted_at, o.title, o.price_cents, o.store, "
        "o.main_link FROM product_links me "
        "CROSS JOIN product_links p ON p.store = me.store AND p.product_id = me.product_id "
        "AND p.kind = 'product' "
        "CROSS JOIN offers o INDEXED BY idx_offers_main_link ON o.main_link = p.url "
        "WHERE me.url = ? AND me.kind = 'product' AND me.product_id IS NOT NULL "
        "AND o.kind = 'product' AND o.deleted = 0 AND o.price_cents IS NOT NULL "
        f"AND o.store IS NOT NULL AND o.origin_message_id IS NULL {window}"
        "GROUP BY o.channel_id, o.message_id"
    )


def model_code_sql(codes: int, windowed: bool) -> str:
    """Offers that share one of `codes` model codes.

    CROSS JOIN pins the order c -> o: the codes are rare, while the planner's own choice scans
    every product offer of the recent window first.
    """
    marks = ", ".join("?" * codes)
    window = "AND o.posted_at >= ? " if windowed else ""
    return (
        "SELECT o.channel_id, o.message_id, o.posted_at, o.title, o.price_cents, o.store, "
        "o.main_link FROM offer_codes c "
        "CROSS JOIN offers o ON o.channel_id = c.channel_id AND o.message_id = c.message_id "
        f"WHERE c.code IN ({marks}) AND o.kind = 'product' AND o.deleted = 0 "
        "AND o.price_cents IS NOT NULL AND o.store IS NOT NULL "
        f"AND o.origin_message_id IS NULL {window}"
        "GROUP BY o.channel_id, o.message_id "
        "ORDER BY o.posted_at, o.channel_id, o.message_id"
    )


class SqliteOfferQueries:
    # Served by idx_offers_store_kind_feed; no LIMIT, because the price filter runs in Python.
    ACTIVE_COUPONS_SQL = (
        "SELECT * FROM offers WHERE store = ? AND kind = 'coupon' AND posted_at >= ? "
        "AND deleted = 0 AND sold_out = 0 "
        "ORDER BY posted_at DESC, channel_id DESC, message_id DESC"
    )

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._repo = SqliteOfferRepository(conn)

    @staticmethod
    def _feed_where(f: FeedFilter) -> tuple[list[str], list[object]]:
        where = [_NOT_REPOST, "o.kind = 'product'"]
        unfiltered = (
            (f.q is None or fts_query(f.q) is None)
            and f.min_cents is None
            and f.max_cents is None
            and not f.stores
            and not f.priced_only
            and f.channel_id is None
        )
        if unfiltered:
            where.append(_NOT_SAME_PRODUCT)
        params: list[object] = []
        match = fts_query(f.q) if f.q is not None else None
        if match is not None:
            where.append("o.id IN (SELECT rowid FROM offers_fts WHERE offers_fts MATCH ?)")
            params.append(match)
        if f.min_cents is not None:
            where.append("o.price_cents >= ?")
            params.append(f.min_cents)
        if f.max_cents is not None:
            where.append("o.price_cents <= ?")
            params.append(f.max_cents)
        if f.stores:
            where.append(f"o.store IN ({', '.join('?' * len(f.stores))})")
            params.extend(f.stores)
        if f.priced_only:
            where.append("o.price_cents IS NOT NULL")
        if f.channel_id is not None:
            where.append("o.channel_id = ?")
            params.append(f.channel_id)
        return where, params

    @staticmethod
    def _coupon_where(f: CouponFilter) -> tuple[list[str], list[object]]:
        where = ["o.kind = 'coupon'", "o.deleted = 0", _NOT_REPOST]
        params: list[object] = []
        if f.since is not None:
            where.append("o.posted_at >= ?")
            params.append(to_iso(f.since))
        if f.stores:
            where.append(f"o.store IN ({', '.join('?' * len(f.stores))})")
            params.extend(f.stores)
        if f.q:
            like = "%" + _escape_like(f.q) + "%"
            clauses = [f"o.{col} LIKE ? ESCAPE '\\'" for col in ("title", "store")]
            # `coupons` is a JSON array: match its elements, never the brackets or quotes.
            clauses.append(
                "EXISTS (SELECT 1 FROM json_each(CASE WHEN json_valid(o.coupons) THEN o.coupons "
                "ELSE '[]' END) WHERE value LIKE ? ESCAPE '\\')"
            )
            params.extend([like] * len(clauses))
            if f.q_stores:
                clauses.append(f"o.store IN ({', '.join('?' * len(f.q_stores))})")
                params.extend(f.q_stores)
            where.append(f"({' OR '.join(clauses)})")
        return where, params

    def _page(
        self,
        from_clause: str,
        columns: str,
        where: list[str],
        params: list[object],
        cursor: FeedCursor | None,
        limit: int,
    ) -> FeedPage:
        if cursor is not None:
            where = [*where, "(o.posted_at, o.channel_id, o.message_id) < (?, ?, ?)"]
            params = [*params, to_iso(cursor.posted_at), cursor.channel_id, cursor.message_id]
        rows = self._conn.execute(
            f"SELECT {columns} FROM {from_clause} WHERE {' AND '.join(where)} "
            "ORDER BY o.posted_at DESC, o.channel_id DESC, o.message_id DESC LIMIT ?",
            (*params, limit + 1),
        ).fetchall()
        cards = tuple(_card(r) for r in rows[:limit])
        more = len(rows) > limit
        return FeedPage(cards, _cursor_of(cards[-1]) if more and cards else None)

    def _count_after(
        self, from_clause: str, where: list[str], params: list[object], since: FeedCursor
    ) -> int:
        # Capped: a stale cursor must not walk the whole feed on every pill poll.
        row = self._conn.execute(
            f"SELECT COUNT(*) FROM (SELECT 1 FROM {from_clause} WHERE {' AND '.join(where)} "
            "AND (o.posted_at, o.channel_id, o.message_id) > (?, ?, ?) LIMIT ?)",
            (*params, to_iso(since.posted_at), since.channel_id, since.message_id, NEWS_COUNT_CAP),
        ).fetchone()
        return int(row[0])

    def feed(self, f: FeedFilter, cursor: FeedCursor | None, limit: int = 30) -> FeedPage:
        where, params = self._feed_where(f)
        collapse = _NOT_SAME_PRODUCT in where
        columns = f"{_CARD_COLUMNS}, {_IMAGE}" + (f", {_SEEN_CHANNELS}" if collapse else "")
        return self._page(_FEED_FROM, columns, where, params, cursor, limit)

    def coupons(self, f: CouponFilter, cursor: FeedCursor | None, limit: int = 30) -> FeedPage:
        where, params = self._coupon_where(f)
        return self._page(_OFFERS_FROM, _CARD_COLUMNS, where, params, cursor, limit)

    def count_feed_after(self, f: FeedFilter, since: FeedCursor) -> int:
        where, params = self._feed_where(f)
        return self._count_after(_FEED_FROM, where, params, since)

    def count_coupons_after(self, f: CouponFilter, since: FeedCursor) -> int:
        where, params = self._coupon_where(f)
        return self._count_after(_OFFERS_FROM, where, params, since)

    def active_coupons(
        self,
        store: str,
        since: datetime,
        price_cents: int | None,
        exclude: tuple[int, int] | None,
        limit: int = 3,
    ) -> list[ActiveCouponView]:
        rows = self._conn.execute(self.ACTIVE_COUPONS_SQL, (store, to_iso(since))).fetchall()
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
        rows = self._conn.execute(
            "SELECT DISTINCT o.store FROM offers o WHERE o.kind = 'coupon' AND o.deleted = 0 "
            f"AND o.store IS NOT NULL AND {_NOT_REPOST} ORDER BY o.store"
        ).fetchall()
        return [str(r[0]) for r in rows]

    def coupon_counts(self, now: datetime, hours: int = 24) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT o.store, COUNT(*) FROM offers o WHERE o.kind = 'coupon' AND o.deleted = 0 "
            f"AND o.posted_at >= ? AND o.store IS NOT NULL AND {_NOT_REPOST} GROUP BY o.store",
            (to_iso(now - timedelta(hours=hours)),),
        ).fetchall()
        return {str(r[0]): int(r[1]) for r in rows}

    # --- same product across stores ----------------------------------------------------------

    def _code_frequencies(self, codes: Sequence[str]) -> dict[str, int]:
        if not codes:
            return {}
        marks = ", ".join("?" * len(codes))
        rows = self._conn.execute(
            "SELECT c.code, COUNT(DISTINCT o.store || '|' || lower(o.title)) FROM offer_codes c "
            "JOIN offers o ON o.channel_id = c.channel_id AND o.message_id = c.message_id "
            f"WHERE c.code IN ({marks}) AND o.kind = 'product' AND o.deleted = 0 "
            "AND o.store IS NOT NULL GROUP BY c.code",
            tuple(codes),
        ).fetchall()
        return {str(r[0]): int(r[1]) for r in rows}

    def _linked(self, base: Offer, since: datetime | None) -> list[StorePrice]:
        """Priced offers of the same product (any store, the base itself included), oldest first.

        Candidates share a rare model code with the base; the title vetoes (brand, capacity, size,
        kit, variant code) then drop what is provably another product.
        """
        found = {(o.channel_id, o.message_id): o for o in self._by_model_code(base, since)}
        for o in self._by_store_product(base, since):
            found.setdefault((o.channel_id, o.message_id), o)
        own = self._as_store_price(base)
        if own is not None and (since is None or base.posted_at >= since):
            found.setdefault((base.channel_id, base.message_id), own)
        return sorted(found.values(), key=lambda o: (o.posted_at, o.channel_id, o.message_id))

    @staticmethod
    def _as_store_price(o: Offer) -> StorePrice | None:
        if o.price_cents is None or o.store is None or o.deleted or o.kind is not OfferKind.product:
            return None
        return StorePrice(
            o.store, o.price_cents, o.posted_at, o.channel_id, o.message_id, o.title, o.main_link
        )

    def _by_store_product(self, base: Offer, since: datetime | None) -> list[StorePrice]:
        """Offers whose link the enricher resolved to the same product id in the same store."""
        if base.main_link is None:
            return []
        params: list[object] = [base.main_link]
        if since is not None:
            params.append(to_iso(since))
        rows = self._conn.execute(store_product_sql(since is not None), tuple(params)).fetchall()
        return [self._row_price(r) for r in rows]

    @staticmethod
    def _row_price(r: sqlite3.Row) -> StorePrice:
        return StorePrice(
            store=str(r["store"]),
            price_cents=int(r["price_cents"]),
            posted_at=from_iso(str(r["posted_at"])),
            channel_id=int(r["channel_id"]),
            message_id=int(r["message_id"]),
            title=str(r["title"]),
            link=r["main_link"],
        )

    def _by_model_code(self, base: Offer, since: datetime | None) -> list[StorePrice]:
        sig = signature(base.title)
        codes = sorted(sig.codes)
        frequency = self._code_frequencies(codes)
        rare = [c for c in codes if 0 < frequency.get(c, 0) <= RARE_MAX_OFFERS]
        if not rare:
            return []
        params: list[object] = list(rare)
        if since is not None:
            params.append(to_iso(since))
        rows = self._conn.execute(
            model_code_sql(len(rare), since is not None), tuple(params)
        ).fetchall()
        found: list[StorePrice] = []
        for r in rows:
            other = signature(str(r["title"]))
            if compatible(sig, other) and specific_codes(sig, other, frequency, RARE_MAX_OFFERS):
                found.append(self._row_price(r))
        return found

    def peers(
        self, keys: Sequence[tuple[int, int]], now: datetime
    ) -> dict[tuple[int, int], tuple[StorePrice, ...]]:
        since = now - timedelta(days=PEER_DAYS)
        out: dict[tuple[int, int], tuple[StorePrice, ...]] = {}
        for channel_id, message_id in keys:
            base = self._repo.get(channel_id, message_id)
            if base is None or base.kind is not OfferKind.product or base.store is None:
                continue
            latest: dict[str, StorePrice] = {}
            for offer in self._linked(base, since):  # oldest first: a newer price replaces
                if offer.store != base.store:
                    latest[offer.store] = offer
            if latest:
                ranked = sorted(latest.values(), key=lambda o: (o.price_cents, o.store))
                out[(channel_id, message_id)] = tuple(ranked[:PEERS_SHOWN])
        return out

    def same_product(self, channel_id: int, message_id: int) -> SameProduct | None:
        base = self._repo.get(channel_id, message_id)
        if base is None or base.kind is not OfferKind.product:
            return None
        return SameProduct(base.title, base.store, tuple(self._linked(base, None)))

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
        since = None if range_days is None else to_iso(now - timedelta(days=range_days))
        matches, next_cursor = self.matches_page(wish_id, cursor, limit, dominant=dominant)
        return ProductHistory(
            stats=stats,
            points=self._points(wish_id, since, dominant=dominant),
            matches=matches,
            next_cursor=next_cursor,
            retro=self._repo.get_retro_run(wish_id),
        )

    def _points(
        self, wish_id: int, since: str | None, dominant: tuple[str, str] | None = None
    ) -> tuple[PricePoint, ...]:
        where = f"{_COMPARABLE_MATCH} AND m.wish_id = ?"
        params: list[object] = [wish_id]
        join = _MATCH_JOIN
        if dominant is not None:
            join = f"{_MATCH_JOIN} {_PL_JOIN}"
            where += f" AND NOT {OTHER_PRODUCT_SQL}"
            params.extend(dominant)
        if since is not None:
            where += " AND m.posted_at >= ?"
            params.append(since)
        # One pass per-day first; only the rare few-days case needs the raw rows as well.
        rows = self._conn.execute(
            "SELECT substr(m.posted_at, 1, 10) AS day, MIN(m.price_cents) AS low "
            f"FROM {join} WHERE {where} GROUP BY day ORDER BY day",
            params,
        ).fetchall()
        if len(rows) < _MIN_DAYS_FOR_DAILY:
            raw = self._conn.execute(
                f"SELECT m.posted_at, m.price_cents FROM {join} WHERE {where} "
                "ORDER BY m.posted_at, m.channel_id, m.message_id",
                params,
            ).fetchall()
            return tuple(
                PricePoint(datetime.fromisoformat(r["posted_at"]), int(r["price_cents"]))
                for r in raw
            )
        # A bucket is a UTC date: park it at noon so it keeps its date in any zone from -12 to +11.
        days = [
            (
                datetime.fromisoformat(r["day"]).replace(tzinfo=UTC) + timedelta(hours=12),
                int(r["low"]),
            )
            for r in rows
        ]
        if len(days) > _MAX_POINTS:
            n = len(days)
            buckets = [
                days[i * n // _MAX_POINTS : (i + 1) * n // _MAX_POINTS] for i in range(_MAX_POINTS)
            ]
            days = [(b[-1][0], min(p for _, p in b)) for b in buckets]
        return tuple(PricePoint(d, p) for d, p in days)

    def matches_page(
        self,
        wish_id: int,
        cursor: FeedCursor | None,
        limit: int = 30,
        dominant: tuple[str, str] | None = None,
    ) -> tuple[tuple[MatchCard, ...], FeedCursor | None]:
        other = "0" if dominant is None else f"CASE WHEN {OTHER_PRODUCT_SQL} THEN 1 ELSE 0 END"
        where = "m.wish_id = ?"
        params: list[object] = [wish_id]
        if cursor is not None:
            where += " AND (m.posted_at, m.channel_id, m.message_id) < (?, ?, ?)"
            params.extend((to_iso(cursor.posted_at), cursor.channel_id, cursor.message_id))
        rows = self._conn.execute(
            f"SELECT {_CARD_COLUMNS}, {_IMAGE}, m.source AS source, "
            f"m.price_cents AS matched_price, {other} AS other_product "
            f"FROM {_MATCH_JOIN} {_PL_JOIN} "
            f"WHERE {where} ORDER BY m.posted_at DESC, m.channel_id DESC, m.message_id DESC "
            "LIMIT ?",
            (*(dominant or ()), *params, limit + 1),
        ).fetchall()
        page = rows[:limit]
        cards = tuple(
            MatchCard(
                _card(r),
                MatchSource(r["source"]),
                None if r["matched_price"] is None else int(r["matched_price"]),
                bool(r["other_product"]),
            )
            for r in page
        )
        more = len(rows) > limit and bool(cards)
        return cards, (_cursor_of(cards[-1].card) if more else None)

    def summaries(self, wish_ids: Sequence[int]) -> dict[int, WishSummary]:
        ids = list(wish_ids)
        counts: dict[int, int] = {}
        if ids:
            marks = ", ".join("?" * len(ids))
            counts = {
                int(r[0]): int(r[1])
                for r in self._conn.execute(
                    f"SELECT wish_id, COUNT(*) FROM offer_matches WHERE wish_id IN ({marks}) "
                    "GROUP BY wish_id",
                    ids,
                )
            }
        dominants = self._repo.dominant_keys(ids)
        out: dict[int, WishSummary] = {}
        for wid in ids:
            dominant = dominants[wid]
            other = "" if dominant is None else f"AND NOT {OTHER_PRODUCT_SQL} "
            rows = self._conn.execute(
                f"SELECT m.price_cents FROM {_MATCH_JOIN} {_PL_JOIN} WHERE m.wish_id = ? "
                f"AND {_COMPARABLE_MATCH} {other}"
                "ORDER BY m.posted_at DESC, m.channel_id DESC, m.message_id DESC LIMIT ?",
                (wid, *(dominant or ()), _RECENT),
            ).fetchall()
            recent = tuple(int(r[0]) for r in reversed(rows))
            out[wid] = WishSummary(recent[-1] if recent else None, counts.get(wid, 0), recent)
        return out

    def product_links(self, pairs: Sequence[tuple[int, int]]) -> dict[tuple[int, int], str]:
        if not pairs:
            return {}
        # Callers pass at most one page of pairs, well under SQLite's variable limit.
        # Row values keep the lookup to one statement whatever the page size.
        values = ", ".join("(?, ?)" for _ in pairs)
        rows = self._conn.execute(
            "SELECT o.channel_id, o.message_id, pl.store, pl.product_id, pl.kind, pl.final_url "
            f"FROM offers o {_PL_JOIN} "
            f"WHERE (o.channel_id, o.message_id) IN (VALUES {values})",
            [v for pair in pairs for v in pair],
        ).fetchall()
        found: dict[tuple[int, int], str] = {}
        for r in rows:
            url = real_product_url(r["store"], r["product_id"], r["kind"], r["final_url"])
            if url is not None:
                found[(int(r["channel_id"]), int(r["message_id"]))] = url
        return found

    def stores_seen(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT store FROM offers WHERE store IS NOT NULL ORDER BY store"
        ).fetchall()
        return [str(r[0]) for r in rows]
