"""`/wishes/{id}/product|matches|history`: a wish's price history and its retroactive search."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from velkgram.accounts import User
from velkgram.offers.api.cards import card_out
from velkgram.offers.api.chart import price_chart_responsive
from velkgram.offers.api.cursor import encode_cursor, parse_cursor
from velkgram.offers.api.schemas import (
    InsightOut,
    MatchOut,
    MatchPageOut,
    PricePointOut,
    ProductStatsOut,
    RetroOut,
    WishProductOut,
    WishRefOut,
)
from velkgram.offers.domain.insight import PriceVerdict, price_insight
from velkgram.offers.domain.models import MatchSource, RetroStatus
from velkgram.offers.ports.queries import FeedCursor, MatchCard, OfferQueries
from velkgram.shared.api_errors import ApiError
from velkgram.shared.api_ids import parse_id
from velkgram.shared.db import Database
from velkgram.shared.ports import Clock

_RANGES: dict[str, int | None] = {"30": 30, "90": 90, "all": None}
_VERDICTS: dict[PriceVerdict, Literal["below", "average", "above", "unknown"]] = {
    PriceVerdict.below: "below",
    PriceVerdict.average: "average",
    PriceVerdict.above: "above",
    PriceVerdict.unknown: "unknown",
}
_ACTIVE_COUPON_HOURS = 24
_PAGE = 30
_MAX_PAGE = 100


@dataclass(frozen=True, slots=True)
class WishInfo:
    """The wish fields this API needs, injected so offers never imports wishlist."""

    id: int
    name: str
    required_terms: tuple[str, ...]
    excluded_terms: tuple[str, ...]
    max_price_cents: int
    enabled: bool
    user_id: int = 1  # owner: the wish's pages open only for them


def build_wish_history_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    current_user: Callable[..., User],
    make_queries: Callable[[Database], OfferQueries],
    channel_names: Callable[[Database], dict[int, str]],
    get_wish: Callable[[Database, int], WishInfo | None],
    request_retro: Callable[[Database, int], None],
    clock: Clock,
    tz: ZoneInfo,
) -> APIRouter:
    router = APIRouter(tags=["wishes"])

    def own_wish(conn: Database, raw_id: str, user: User) -> WishInfo:
        """The user's own wish; someone else's looks exactly like one that does not exist."""
        wish_id = parse_id(raw_id)
        wish = get_wish(conn, wish_id) if wish_id else None
        if wish is None or wish.user_id != user.id:
            raise ApiError(404, "not_found", "Desejo não encontrado")
        return wish

    def match_out(m: MatchCard, names: dict[int, str], counts: dict[str, int]) -> MatchOut:
        base = card_out(m.card, names, counts)
        return MatchOut(
            **base.model_dump(),
            source="retro" if m.source is MatchSource.retro else "live",
            matched_price_cents=m.matched_price_cents,
            other_product=m.other_product,
        )

    def match_page(
        matches: tuple[MatchCard, ...],
        next_cursor: FeedCursor | None,
        names: dict[int, str],
        counts: dict[str, int],
    ) -> MatchPageOut:
        return MatchPageOut(
            items=[match_out(m, names, counts) for m in matches],
            next_cursor=encode_cursor(next_cursor) if next_cursor and matches else None,
        )

    @router.get("/wishes/{wish_id}/product", response_model=WishProductOut)
    def product(
        wish_id: str,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
        range_key: Annotated[Literal["30", "90", "all"], Query(alias="range")] = "90",
        limit: Annotated[int, Query(ge=1, le=_MAX_PAGE)] = _PAGE,
    ) -> WishProductOut:
        wish = own_wish(conn, wish_id, user)
        queries = make_queries(conn)
        now = clock.now()
        history = queries.product(wish.id, now, _RANGES[range_key], None, limit)
        insight = price_insight(history.stats.last_cents, [p.price_cents for p in history.points])
        counts = queries.coupon_counts(now, _ACTIVE_COUPON_HOURS)
        return WishProductOut(
            wish=WishRefOut(id=wish.id, name=wish.name, max_price_cents=wish.max_price_cents),
            range=range_key,
            stats=ProductStatsOut(
                lowest_cents=history.stats.lowest_cents,
                current_cents=history.stats.last_cents,
                offer_count=history.stats.match_count,
            ),
            insight=InsightOut(
                verdict=_VERDICTS[insight.verdict], average_cents=insight.average_cents
            ),
            points=[
                PricePointOut(at=p.posted_at, price_cents=p.price_cents) for p in history.points
            ],
            chart_svg=price_chart_responsive(history.points, wish.max_price_cents, tz),
            matches=match_page(history.matches, history.next_cursor, channel_names(conn), counts),
            retro=RetroOut(status=history.retro.status.value if history.retro else "running"),
        )

    @router.get("/wishes/{wish_id}/matches", response_model=MatchPageOut)
    def matches(
        wish_id: str,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=_MAX_PAGE)] = _PAGE,
    ) -> MatchPageOut:
        wish = own_wish(conn, wish_id, user)
        queries = make_queries(conn)
        found, next_cursor = queries.matches_page(wish.id, parse_cursor(cursor), limit)
        counts = queries.coupon_counts(clock.now(), _ACTIVE_COUPON_HOURS)
        return match_page(found, next_cursor, channel_names(conn), counts)

    @router.get("/wishes/{wish_id}/history", response_model=RetroOut)
    def history(
        wish_id: str,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> RetroOut:
        wish = own_wish(conn, wish_id, user)
        run = make_queries(conn).product(wish.id, clock.now(), None, None, 1).retro
        return RetroOut(status=run.status.value if run else "running")

    @router.post("/wishes/{wish_id}/history/retry", response_model=RetroOut, status_code=202)
    def retry(
        wish_id: str,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> RetroOut:
        wish = own_wish(conn, wish_id, user)
        request_retro(conn, wish.id)
        return RetroOut(status=RetroStatus.running.value)

    return router
