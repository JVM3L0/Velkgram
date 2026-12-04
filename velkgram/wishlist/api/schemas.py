"""Request and response models of the wishes endpoints (the public contract)."""

from pydantic import BaseModel, Field


class WishIn(BaseModel):
    name: str = Field(max_length=200)
    required_terms: list[str] = Field(max_length=50)
    """Each term may list alternatives as `a|b|c`."""
    excluded_terms: list[str] = Field(default_factory=list, max_length=50)
    max_price_cents: int = Field(le=2**62)
    enabled: bool = True


class EnabledIn(BaseModel):
    enabled: bool


class WishStatsOut(BaseModel):
    last_price_cents: int | None
    previous_price_cents: int | None
    match_count: int
    recent_prices_cents: list[int]
    """The latest comparable prices, oldest first, for a sparkline."""


class WishOut(BaseModel):
    id: int
    name: str
    required_terms: list[str]
    excluded_terms: list[str]
    max_price_cents: int
    enabled: bool
    stats: WishStatsOut | None = None
    """Only on the list; absent on a single wish."""
