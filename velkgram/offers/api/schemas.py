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
    newest_cursor: str
    """Pass it as `since` to `/offers/new` to count what arrives after this page was read."""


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
