"""`/offers`: the feed, its filters and the live count of new offers."""

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from velkgram.offers.api.cursor import encode_cursor, parse_cursor, render_cursor
from velkgram.offers.api.schemas import (
    ChannelOption,
    CouponTierOut,
    FeedOut,
    FiltersOut,
    NewCountOut,
    OfferCardOut,
    PeerOut,
    StoreOption,
)
from velkgram.offers.domain.models import OfferKind
from velkgram.offers.domain.title import STORE_TITLES
from velkgram.offers.ports.queries import (
    NEWS_COUNT_CAP,
    FeedCursor,
    FeedFilter,
    OfferCard,
    OfferQueries,
    StorePrice,
)
from velkgram.offers.web.format import card_image, safe_href
from velkgram.shared.db import Database
from velkgram.shared.ports import Clock

_ACTIVE_COUPON_HOURS = 24
MAX_PAGE = 100
DEFAULT_PAGE = 30


def card_out(
    card: OfferCard,
    names: dict[int, str],
    store_counts: dict[str, int],
    peers: tuple[StorePrice, ...] = (),
) -> OfferCardOut:
    is_coupon = card.kind is OfferKind.coupon
    return OfferCardOut(
        channel_id=str(card.channel_id),
        message_id=str(card.message_id),
        channel_name=names.get(card.channel_id),
        posted_at=card.posted_at,
        kind="coupon" if is_coupon else "product",
        title=card.title,
        price_cents=card.price_cents,
        store=card.store,
        store_name=STORE_TITLES.get(card.store, card.store) if card.store else None,
        link=safe_href(card.main_link),
        product_url=safe_href(card.product_url),
        image_url=card_image(card),
        sold_out=card.sold_out,
        deleted=card.deleted,
        comparable=card.comparable,
        repost_count=card.repost_count,
        seen_channels=[names[c] for c in card.seen_channel_ids if c in names],
        store_coupons=0 if is_coupon else store_counts.get(card.store or "", 0),
        peers=[
            PeerOut(
                store=p.store,
                store_name=STORE_TITLES.get(p.store, p.store),
                price_cents=p.price_cents,
                cheaper=card.price_cents is not None and p.price_cents < card.price_cents,
            )
            for p in peers
        ],
        coupons=list(card.coupons),
        coupon_discount=card.coupon_discount,
        coupon_min_cents=card.coupon_min_cents,
        coupon_scope=card.coupon_scope,
        coupon_tiers=[
            CouponTierOut(
                discount=t.discount,
                min_cents=t.min_cents,
                cap_cents=t.cap_cents,
                codes=list(t.codes),
            )
            for t in card.coupon_tiers
        ],
        redeem_link=safe_href(card.redeem_link),
        cart_link=safe_href(card.cart_link),
        text=card.text,
    )


def build_offers_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    make_queries: Callable[[Database], OfferQueries],
    channel_names: Callable[[Database], dict[int, str]],
    clock: Clock,
) -> APIRouter:
    router = APIRouter(tags=["offers"])

    def feed_filter(
        names: dict[int, str],
        q: str,
        min_cents: int | None,
        max_cents: int | None,
        stores: list[str],
        priced: bool,
        channel: str | None,
    ) -> FeedFilter:
        channel_id = int(channel) if channel and channel.lstrip("-").isdigit() else None
        return FeedFilter(
            q=q.strip() or None,
            min_cents=min_cents,
            max_cents=max_cents,
            stores=tuple(dict.fromkeys(s for s in stores if s)),
            priced_only=priced,
            channel_id=channel_id if channel_id in names else None,
        )

    @router.get("/offers", response_model=FeedOut)
    def feed(
        conn: Annotated[Database, Depends(get_conn)],
        q: str = "",
        min_cents: Annotated[int | None, Query(alias="min", ge=0)] = None,
        max_cents: Annotated[int | None, Query(alias="max", ge=0)] = None,
        store: Annotated[list[str] | None, Query()] = None,
        priced: bool = False,
        channel: str | None = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
    ) -> FeedOut:
        names = channel_names(conn)
        flt = feed_filter(names, q, min_cents, max_cents, store or [], priced, channel)
        queries = make_queries(conn)
        page = queries.feed(flt, parse_cursor(cursor), limit)
        now = clock.now()
        counts = queries.coupon_counts(now, _ACTIVE_COUPON_HOURS)
        peers = queries.peers([(c.channel_id, c.message_id) for c in page.cards], now)
        items = [
            card_out(c, names, counts, peers.get((c.channel_id, c.message_id), ()))
            for c in page.cards
        ]
        newest = render_cursor(now) if not page.cards else _cursor_of(page.cards[0])
        return FeedOut(
            items=items,
            next_cursor=encode_cursor(page.next_cursor) if page.next_cursor and items else None,
            newest_cursor=encode_cursor(newest),
        )

    @router.get("/offers/new", response_model=NewCountOut)
    def feed_new(
        conn: Annotated[Database, Depends(get_conn)],
        since: str,
        q: str = "",
        min_cents: Annotated[int | None, Query(alias="min", ge=0)] = None,
        max_cents: Annotated[int | None, Query(alias="max", ge=0)] = None,
        store: Annotated[list[str] | None, Query()] = None,
        priced: bool = False,
        channel: str | None = None,
    ) -> NewCountOut:
        after = parse_cursor(since, field="since")
        assert after is not None  # `since` is required and non-empty
        flt = feed_filter(
            channel_names(conn), q, min_cents, max_cents, store or [], priced, channel
        )
        count = make_queries(conn).count_feed_after(flt, after)
        return NewCountOut(count=count, capped=count >= NEWS_COUNT_CAP)

    @router.get("/offers/filters", response_model=FiltersOut)
    def filters(conn: Annotated[Database, Depends(get_conn)]) -> FiltersOut:
        names = channel_names(conn)
        return FiltersOut(
            stores=[
                StoreOption(key=s, name=STORE_TITLES.get(s, s))
                for s in make_queries(conn).stores_seen()
            ],
            channels=[
                ChannelOption(id=str(i), name=n)
                for i, n in sorted(names.items(), key=lambda kv: kv[1].casefold())
            ],
        )

    return router


def _cursor_of(card: OfferCard) -> FeedCursor:
    return FeedCursor(card.posted_at, card.channel_id, card.message_id)
