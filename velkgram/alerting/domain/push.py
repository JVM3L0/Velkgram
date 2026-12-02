"""Web Push subscriptions and the guard for the endpoints the server will call."""

import json
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

from velkgram.alerting.domain.format import format_brl
from velkgram.alerting.domain.models import AlertMessage

MAX_SUBSCRIPTIONS_PER_USER = 10
_MAX_ENDPOINT_LENGTH = 2048

# The server POSTs to whatever endpoint a user registers, so only the push services browsers
# really use are accepted: an exact host, or a subdomain of the listed suffixes.
_EXACT_HOSTS = frozenset({"fcm.googleapis.com"})
_HOST_SUFFIXES = (".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")


@dataclass(frozen=True, slots=True)
class PushSubscription:
    id: int | None
    user_id: int
    endpoint: str  # a capability URL: never log it or render it
    p256dh: str
    auth: str
    created_at: datetime


def is_allowed_endpoint(url: object) -> bool:
    """True only for an https URL on a known push service, with no userinfo or odd port."""
    if not isinstance(url, str) or not url or len(url) > _MAX_ENDPOINT_LENGTH:
        return False
    if any(ord(ch) <= 0x20 or ord(ch) == 0x7F or ch == "\\" for ch in url):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != "https" or parts.username is not None or parts.password is not None:
        return False
    if port not in (None, 443) or "@" in parts.netloc:
        return False
    host = parts.hostname or ""
    return host in _EXACT_HOSTS or host.endswith(_HOST_SUFFIXES)


_BODY_MAX = 120
_ALERTS_URL = "/alerts"


def push_payload(message: AlertMessage) -> str:
    """Compact JSON for the service worker: title, one body line and where a tap goes."""
    text_line = next((ln.strip() for ln in message.text.splitlines() if ln.strip()), "")
    title_line = next((ln.strip() for ln in message.title.splitlines() if ln.strip()), "")
    head = title_line or text_line
    if message.price_cents is not None:
        price = format_brl(message.price_cents)
        head = head if price in head else f"{head} · {price}" if head else price
    body = head or "Nova oferta"
    if len(body) > _BODY_MAX:
        body = body[: _BODY_MAX - 1] + "…"
    data = {"title": message.wish_name, "body": body, "url": _ALERTS_URL}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
