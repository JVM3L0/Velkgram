"""SQL fragments and row mappers shared by the offers read queries.

Plain text SQL with named parameters: these statements are joins, correlated sub-selects and
keyset comparisons that read better (and plan the same) as SQL than as a builder chain.
"""

import re
from collections.abc import Sequence

from sqlalchemy import Row

from velkgram.offers.adapters.postgres.repository import decode_tiers
from velkgram.offers.domain.models import OfferKind
from velkgram.offers.domain.product_url import real_product_url
from velkgram.offers.ports.queries import FeedCursor, OfferCard, StorePrice

MAX_SEARCH_TERMS = 32

MATCH_JOIN = (
    "offer_matches m JOIN offers o ON o.channel_id = m.channel_id AND o.message_id = m.message_id"
)
PL_JOIN = "LEFT JOIN product_links pl ON pl.url = o.main_link"
COMPARABLE_MATCH = "m.price_cents IS NOT NULL AND o.comparable"

FEED_FROM = "offers o LEFT JOIN product_links pl ON pl.url = o.main_link"
OFFERS_FROM = "offers o"
COLLAPSE = "interval '1 day'"  # 24 h window of the same-product collapse


def not_repost(outer: str, inner: str) -> str:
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


NOT_REPOST = not_repost("o", "r")

# Hides `o` when a newer visible offer of the same product and price sits within 24 h.
# `pl.product_id IS NOT NULL` leads so unenriched rows short-circuit.
NOT_SAME_PRODUCT = (
    "NOT (pl.product_id IS NOT NULL AND o.price_cents IS NOT NULL AND EXISTS ("
    "SELECT 1 FROM product_links px JOIN offers x ON x.main_link = px.url "
    "WHERE px.store = pl.store AND px.product_id = pl.product_id "
    "AND x.price_cents = o.price_cents AND x.kind = 'product' AND NOT x.deleted "
    f"AND {not_repost('x', 'xr')} "
    "AND (x.posted_at, x.channel_id, x.message_id) > (o.posted_at, o.channel_id, o.message_id) "
    f"AND x.posted_at - o.posted_at <= {COLLAPSE}))"
)

# Channels of the offers `o` hides (same product and price, older, within 24 h, visible).
SEEN_CHANNELS = (
    "(SELECT string_agg(DISTINCT h.channel_id::text, ',') FROM product_links ph "
    "JOIN offers h ON h.main_link = ph.url "
    "WHERE pl.product_id IS NOT NULL AND o.price_cents IS NOT NULL "
    "AND ph.store = pl.store AND ph.product_id = pl.product_id "
    "AND h.price_cents = o.price_cents AND h.kind = 'product' AND NOT h.deleted "
    f"AND {not_repost('h', 'hr')} "
    "AND (h.posted_at, h.channel_id, h.message_id) < (o.posted_at, o.channel_id, o.message_id) "
    f"AND o.posted_at - h.posted_at <= {COLLAPSE}) AS seen_channels"
)
# Amazon serves product images by ASIN from its CDN, so the datacenter-blocked page scrape is not
# needed: a product with no scraped image falls back to that URL (the browser loads it).
AMAZON_ASIN_IMAGE = (
    "'https://m.media-amazon.com/images/P/' || pl.product_id || '.01._SCLZZZZZZZ_.jpg'"
)
# The picture Telegram shows on the post, read from the channel's public web view.
POST_IMAGE = (
    "(SELECT pi.url FROM post_images pi "
    "WHERE pi.channel_id = o.channel_id AND pi.message_id = o.message_id)"
)
# Order: the store's own image, the Telegram post's picture, then the Amazon ASIN image.
IMAGE = (
    "COALESCE("
    "CASE WHEN pl.kind = 'product' AND pl.product_id IS NOT NULL THEN pl.image_url END, "
    f"{POST_IMAGE}, "
    "CASE WHEN pl.kind = 'product' AND pl.product_id IS NOT NULL AND pl.store = 'amazon' "
    f"THEN {AMAZON_ASIN_IMAGE} END) AS image_url"
    ", pl.store AS pl_store, pl.product_id AS pl_product_id, pl.kind AS pl_kind, "
    "pl.final_url AS pl_final_url"
)

CARD_COLUMNS = (
    "o.channel_id, o.message_id, o.posted_at, o.title, o.price_cents, o.store, o.main_link, "
    "o.has_photo, o.sold_out, o.deleted, o.comparable, o.kind, o.coupons, o.coupon_discount, "
    "o.coupon_min_cents, o.coupon_scope, o.redeem_link, o.cart_link, o.coupon_tiers, o.text, "
    "(SELECT COUNT(*) FROM offers r WHERE r.origin_channel_id = o.channel_id "
    "AND r.origin_message_id = o.message_id) AS repost_count"
)

RUNS = re.compile(r"[^\W_]+")


def ts_query(q: str) -> str | None:
    """A `to_tsquery` string for the `vg_simple` configuration, or None when nothing is left.

    Each whitespace-separated word becomes its alphanumeric runs joined as a phrase (`<->`), which
    is what the SQLite FTS5 query did with a quoted token; words are AND-ed, and only the last run
    of the last word matches by prefix. Letters and digits are all that reaches the query text.
    """
    words = [RUNS.findall(w) for w in q.split()]
    words = [w for w in words if w][:MAX_SEARCH_TERMS]
    if not words:
        return None
    parts = []
    for i, runs in enumerate(words):
        quoted = [f"'{r}'" for r in runs]
        if i == len(words) - 1:
            quoted[-1] += ":*"
        parts.append("(" + " <-> ".join(quoted) + ")")
    return " & ".join(parts)


class Params:
    """Collects named bind parameters, standing in for positional `?` placeholders."""

    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def add(self, value: object) -> str:
        name = f"p{len(self.values)}"
        self.values[name] = value
        return f":{name}"

    def many(self, values: Sequence[object]) -> str:
        return ", ".join(self.add(v) for v in values)


def other_product(p: Params, dominant: tuple[str, str]) -> str:
    """A link whose product key differs from the dominant (store, product_id).

    Needs `product_links pl` joined; unkeyed links are never "other".
    """
    return (
        "(pl.store IS NOT NULL AND pl.product_id IS NOT NULL AND "
        f"(pl.store <> {p.add(dominant[0])} OR pl.product_id <> {p.add(dominant[1])}))"
    )


def seen_channels(row: Row) -> tuple[int, ...]:
    own = int(row.channel_id)
    seen = row._mapping.get("seen_channels")
    if seen is None:
        return (own,)
    others = sorted({int(c) for c in str(seen).split(",")} - {own})
    return (own, *others)


def card(row: Row) -> OfferCard:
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
        seen_channel_ids=seen_channels(row),
    )


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def cursor_of(card: OfferCard) -> FeedCursor:
    return FeedCursor(card.posted_at, card.channel_id, card.message_id)


def row_price(r: Row) -> StorePrice:
    return StorePrice(
        store=str(r.store),
        price_cents=int(r.price_cents),
        posted_at=r.posted_at,
        channel_id=int(r.channel_id),
        message_id=int(r.message_id),
        title=str(r.title),
        link=r.main_link,
    )


OFFER_PRICE_COLUMNS = (
    "o.channel_id, o.message_id, o.posted_at, o.title, o.price_cents, o.store, o.main_link"
)
