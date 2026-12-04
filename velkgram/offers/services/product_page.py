"""What a product page shows, as data: the price series, the stats and one row per store.

Shared by the product and the wish-history API, so both read the same numbers.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from velkgram.offers.domain.lowest import CURRENT_WINDOW_DAYS, current_lowest, daily_lowest
from velkgram.offers.domain.models import ProductStats
from velkgram.offers.ports.queries import PricePoint, StorePrice

MAX_POINTS = 200


@dataclass(frozen=True, slots=True)
class ProductSeries:
    stats: ProductStats
    points: tuple[PricePoint, ...]


@dataclass(frozen=True, slots=True)
class StoreSummary:
    """One store of the product: where it stands now and what it has been."""

    store: str
    latest_cents: int
    lowest_cents: int
    lowest_at: datetime
    offers: int
    last_seen_at: datetime
    history_cents: tuple[int, ...]
    """Prices in the order they were posted, for a sparkline."""
    link: str | None
    cheapest_now: bool


def product_series(
    offers: Sequence[StorePrice], now: datetime, range_days: int | None
) -> ProductSeries:
    """The chart points of the range (`None` = everything) and the headline stats."""
    rows = [(o.posted_at, o.price_cents, o.store) for o in offers]
    since = None if range_days is None else now - timedelta(days=range_days)
    current = current_lowest(rows, now, CURRENT_WINDOW_DAYS)
    series = [PricePoint(t, c) for t, c in daily_lowest(rows, since)][-MAX_POINTS:]
    if current is not None and series and series[-1].price_cents != current:
        series.append(PricePoint(now, current))  # the chart ends where the summary says we are
    stats = ProductStats(
        lowest_cents=min((r[1] for r in rows), default=None),
        avg_30d_cents=None,
        last_cents=current,
        match_count=len(rows),
    )
    return ProductSeries(stats, tuple(series))


def store_summaries(offers: Sequence[StorePrice]) -> list[StoreSummary]:
    """One summary per store, cheapest current price first. `offers` is oldest first."""
    by_store: dict[str, list[StorePrice]] = {}
    for o in offers:
        by_store.setdefault(o.store, []).append(o)
    cheapest = min((h[-1].price_cents for h in by_store.values()), default=0)
    summaries: list[StoreSummary] = []
    for store, history in by_store.items():
        low = min(history, key=lambda o: (o.price_cents, o.posted_at))
        last = history[-1]
        summaries.append(
            StoreSummary(
                store=store,
                latest_cents=last.price_cents,
                lowest_cents=low.price_cents,
                lowest_at=low.posted_at,
                offers=len(history),
                last_seen_at=last.posted_at,
                history_cents=tuple(o.price_cents for o in history),
                link=last.link,
                cheapest_now=last.price_cents == cheapest,
            )
        )
    summaries.sort(key=lambda s: s.latest_cents)
    return summaries
