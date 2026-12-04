"""Response models of the offers endpoints (the public contract).

Telegram ids are 64-bit, so every channel and message id is a string: a JavaScript number
loses precision above 2^53.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class PeerOut(BaseModel):
    """The same product in another store: its latest price."""

    store: str
    store_name: str
    price_cents: int
    cheaper: bool
    """Cheaper than the card's own price."""


class CouponTierOut(BaseModel):
    discount: str
    min_cents: int | None
    cap_cents: int | None
    codes: list[str]


class OfferCardOut(BaseModel):
    channel_id: str
    message_id: str
    channel_name: str | None
    posted_at: datetime
    kind: Literal["product", "coupon"]
    title: str
    price_cents: int | None
    store: str | None
    store_name: str | None
    link: str | None
    product_url: str | None
    image_url: str | None
    sold_out: bool
    deleted: bool
    comparable: bool
    repost_count: int
    seen_channels: list[str]
    """Names of the channels that posted this product at this price within 24 h."""
    store_coupons: int
    """Active coupons of the card's store (0 for coupons themselves)."""
    peers: list[PeerOut]
    coupons: list[str]
    coupon_discount: str | None
    coupon_min_cents: int | None
    coupon_scope: str | None
    coupon_tiers: list[CouponTierOut]
    redeem_link: str | None
    cart_link: str | None
    text: str | None


class FeedOut(BaseModel):
    items: list[OfferCardOut]
    next_cursor: str | None
    newest_cursor: str | None
    """Pass it as `since` to `/offers/new` to count what arrives after the list was read.

    Only on the first page (no `cursor` given): later pages must not move the counting point."""


class NewCountOut(BaseModel):
    count: int
    capped: bool
    """True when the count hit the cap: show "N+"."""


class StoreOption(BaseModel):
    key: str
    name: str


class ChannelOption(BaseModel):
    id: str
    name: str


class FiltersOut(BaseModel):
    stores: list[StoreOption]
    channels: list[ChannelOption]


class ProductStatsOut(BaseModel):
    lowest_cents: int | None
    current_cents: int | None
    """The cheapest of each store's latest price in the recent window."""
    offer_count: int


class InsightOut(BaseModel):
    verdict: Literal["below", "average", "above", "unknown"]
    average_cents: int | None


class PricePointOut(BaseModel):
    at: datetime
    price_cents: int


class StoreRowOut(BaseModel):
    store: str
    store_name: str
    latest_cents: int
    lowest_cents: int
    lowest_at: datetime
    offers: int
    last_seen_at: datetime
    history_cents: list[int]
    """Prices in posting order (up to the last 40), for a sparkline."""
    link: str | None
    cheapest_now: bool


class StoreOfferOut(BaseModel):
    store: str
    store_name: str
    price_cents: int
    at: datetime
    link: str | None
    channel_id: str
    message_id: str


class ProductOut(BaseModel):
    channel_id: str
    message_id: str
    title: str
    store: str | None
    range: Literal["30", "90", "all"]
    stats: ProductStatsOut
    insight: InsightOut
    points: list[PricePointOut]
    chart_svg: str
    """The price chart, three sizes of one SVG (compact, medium, wide) for the stylesheet to pick.
    Server-built with every text escaped, so the front may inline it as it is."""
    stores: list[StoreRowOut]
    other_stores: bool
    """True when the product is sold in a store other than the offer's own."""
    offers: list[StoreOfferOut]
    """The latest offers across stores, newest first (up to 50)."""


class MatchOut(OfferCardOut):
    """An offer that matched a wish."""

    source: Literal["live", "retro"]
    """`retro` rows come from the historical search, not from a live alert."""
    matched_price_cents: int | None
    other_product: bool
    """Not the product this wish mostly matches: kept in the list, left out of chart and stats."""


class MatchPageOut(BaseModel):
    items: list[MatchOut]
    next_cursor: str | None


class WishRefOut(BaseModel):
    id: int
    name: str
    max_price_cents: int


class RetroOut(BaseModel):
    status: Literal["running", "done", "failed"]
    """`running` also stands for "not searched yet": the collector picks it up."""


class WishProductOut(BaseModel):
    wish: WishRefOut
    range: Literal["30", "90", "all"]
    stats: ProductStatsOut
    insight: InsightOut
    points: list[PricePointOut]
    chart_svg: str
    """As on `ProductOut`, with the wish's alert price drawn as a line."""
    matches: MatchPageOut
    retro: RetroOut
