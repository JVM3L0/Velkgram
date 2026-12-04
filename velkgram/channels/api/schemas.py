"""Request and response models of the channels endpoints (the public contract)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ChannelOut(BaseModel):
    id: int
    ref: str
    """`@username` or `+invite-hash`."""
    telegram_id: str | None
    """A string: Telegram ids are 64-bit. Null until the collector resolves the channel."""
    name: str | None
    status: Literal["pending", "active", "error"]
    error: str | None
    enabled: bool
    silent_after_hours: int
    last_message_at: datetime | None
    created_at: datetime


class NewChannelIn(BaseModel):
    ref: str = Field(max_length=200)
    """`@canal`, `t.me/canal` or an invite link."""


class EnabledIn(BaseModel):
    enabled: bool
