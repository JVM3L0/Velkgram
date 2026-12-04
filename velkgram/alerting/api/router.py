"""`/alerts`: the signed-in user's alert history."""

import base64
import binascii
import logging
from collections.abc import Callable, Iterator, Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from velkgram.accounts import User
from velkgram.alerting import Alert, AlertKind, AlertQueries, telegram_link
from velkgram.alerting.api.schemas import AlertOut, AlertPageOut
from velkgram.alerting.web.router import ERROR_NOTES, coupon_codes, offer_pair
from velkgram.shared.api_errors import ApiError
from velkgram.shared.db import Database

logger = logging.getLogger(__name__)

MAX_PAGE = 100
DEFAULT_PAGE = 50
_MAX_OFFSET = 1_000_000


def _encode(offset: int) -> str:
    return base64.urlsafe_b64encode(f"o{offset}".encode()).decode().rstrip("=")


def _decode(raw: str | None) -> int:
    """The offset behind an opaque cursor; 0 when absent, a 400 when malformed."""
    if not raw:
        return 0
    try:
        text = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        offset = int(text.removeprefix("o")) if text.startswith("o") else -1
    except (binascii.Error, UnicodeDecodeError, ValueError):
        offset = -1
    if not 0 <= offset <= _MAX_OFFSET:
        raise ApiError(400, "validation", "Cursor inválido", {"cursor": "Cursor inválido"})
    return offset


def build_alerts_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    current_user: Callable[..., User],
    make_queries: Callable[[Database], AlertQueries],
    user_wish_ids: Callable[[Database, int], list[int]],
    wish_names: Callable[[Database], dict[int, str]],
    channel_names: Callable[[Database], dict[int, str]],
    product_links: Callable[[Database, Sequence[tuple[int, int]]], dict[tuple[int, int], str]],
) -> APIRouter:
    router = APIRouter(tags=["alerts"])

    def lookup_links(conn: Database, alerts: Sequence[Alert]) -> dict[tuple[int, int], str]:
        if not alerts:
            return {}
        try:
            return product_links(conn, [offer_pair(a) for a in alerts])
        except Exception:
            logger.exception("product_links_failed")
            return {}

    @router.get("/alerts", response_model=AlertPageOut)
    def list_alerts(
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
    ) -> AlertPageOut:
        offset = _decode(cursor)
        fetched = make_queries(conn).history(
            limit + 1, offset, wish_ids=user_wish_ids(conn, user.id or 0)
        )
        shown = fetched[:limit]
        wishes, channels = wish_names(conn), channel_names(conn)
        links = lookup_links(conn, shown)
        items = [
            AlertOut(
                kind="coupon" if a.kind is AlertKind.coupon else "offer",
                status=a.status.value,
                wish_id=a.wish_id,
                wish=wishes.get(a.wish_id, f"#{a.wish_id}"),
                channel_id=str(a.channel_id),
                message_id=str(a.message_id),
                channel=channels.get(a.channel_id, str(a.channel_id)),
                price_cents=a.price_cents,
                over_max=a.over_max,
                coupon_codes=coupon_codes(a),
                dedup_keys=len(a.dedup_keys),
                latency_telegram_ms=a.latency_telegram_ms,
                latency_internal_ms=a.latency_internal_ms,
                created_at=a.created_at,
                telegram_url=telegram_link(a.channel_id, a.message_id),
                product_url=links.get(offer_pair(a)),
                error_note=ERROR_NOTES.get(a.last_error or ""),
            )
            for a in shown
        ]
        return AlertPageOut(
            items=items, next_cursor=_encode(offset + limit) if len(fetched) > limit else None
        )

    return router
