"""Response models of the alerts endpoint (the public contract)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AlertOut(BaseModel):
    kind: Literal["offer", "coupon"]
    status: Literal["sent", "failed", "pending", "expired"]
    wish_id: int
    wish: str
    channel_id: str
    message_id: str
    channel: str
    price_cents: int | None
    over_max: bool
    """The price was above the wish's maximum (a coupon made it eligible)."""
    coupon_codes: list[str]
    dedup_keys: int
    """How many suppressed duplicates this alert stands for."""
    latency_telegram_ms: int
    latency_internal_ms: int
    created_at: datetime
    telegram_url: str | None
    product_url: str | None
    error_note: str | None


class AlertPageOut(BaseModel):
    items: list[AlertOut]
    next_cursor: str | None
