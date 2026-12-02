"""Web Push subscriptions and the guard for the endpoints the server will call."""

from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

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
