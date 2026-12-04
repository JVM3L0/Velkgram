"""Request and response models of the wishes endpoints (the public contract)."""

from typing import Annotated

from pydantic import BaseModel, Field

Term = Annotated[str, Field(max_length=200)]


class _WishFields(BaseModel):
    name: str = Field(max_length=200)
    required_terms: list[Term] = Field(max_length=50)
    """Each term may list alternatives as `a|b|c`."""
    excluded_terms: list[Term] = Field(default_factory=list, max_length=50)
    max_price_cents: int = Field(le=2**62)


class WishIn(_WishFields):
    enabled: bool = True


class WishUpdateIn(_WishFields):
    """Leaving `enabled` out keeps the wish as it is (a paused wish stays paused)."""

    enabled: bool | None = None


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
