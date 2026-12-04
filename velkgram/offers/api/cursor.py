"""Opaque pagination cursors: a `FeedCursor` as URL-safe base64. Clients never parse them."""

import base64
import binascii
from datetime import datetime, timedelta

from velkgram.offers.ports.queries import FeedCursor
from velkgram.offers.web.format import SQLITE_MAX_INT
from velkgram.shared.api_errors import ApiError

_RENDER_MARGIN = timedelta(seconds=60)


def encode_cursor(c: FeedCursor) -> str:
    raw = f"{c.posted_at.isoformat()}|{c.channel_id}|{c.message_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode(raw: str) -> FeedCursor | None:
    try:
        text = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        stamp, channel, message = text.split("|")
        posted_at = datetime.fromisoformat(stamp)
        channel_id, message_id = int(channel), int(message)
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    if posted_at.tzinfo is None or not all(
        abs(v) <= SQLITE_MAX_INT for v in (channel_id, message_id)
    ):
        return None
    return FeedCursor(posted_at, channel_id, message_id)


def parse_cursor(raw: str | None, *, field: str = "cursor") -> FeedCursor | None:
    """The cursor in `raw`; None when absent; a 400 `validation` error when malformed."""
    if not raw:
        return None
    cursor = _decode(raw)
    if cursor is None:
        raise ApiError(400, "validation", "Cursor inválido", {field: "Cursor inválido"})
    return cursor


def render_cursor(now: datetime) -> FeedCursor:
    """Sorts after every row posted up to a minute before `now`: an empty list counts what arrives.

    `posted_at` is the Telegram message date (whole seconds, earlier than ingestion), so a bare
    render time would miss an offer posted around it.
    """
    return FeedCursor((now - _RENDER_MARGIN).replace(microsecond=0), SQLITE_MAX_INT, SQLITE_MAX_INT)
