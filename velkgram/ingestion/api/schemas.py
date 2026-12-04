"""Response models of the system status endpoint (the public contract)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class BannerOut(BaseModel):
    kind: Literal["ok", "warning", "error"]
    title: str
    detail: str


class CollectorOut(BaseModel):
    state: Literal["connected", "reconnecting", "fatal"]
    reason: str | None
    last_seen_at: datetime
    stale: bool
    """No heartbeat for longer than the stale threshold."""
    messages_seen: int
    alerts_sent: int


class ChannelActivityOut(BaseModel):
    name: str
    last_message_at: datetime | None
    silent: bool
    silent_after_hours: int


class FailureOut(BaseModel):
    wish: str
    status: str
    at: datetime


class EnrichOut(BaseModel):
    last_run_at: datetime | None
    pending: int
    blocked: int


class BotOut(BaseModel):
    status: str
    """`ok`, `needs_start`, `disabled` or an error code."""
    detail: str | None


class SystemStatusOut(BaseModel):
    banner: BannerOut
    collector: CollectorOut | None
    stale_after_seconds: int
    channels: list[ChannelActivityOut]
    failures: list[FailureOut]
    enrich: EnrichOut
    """Link enrichment: empty counts until its first run."""
    bot: BotOut | None
