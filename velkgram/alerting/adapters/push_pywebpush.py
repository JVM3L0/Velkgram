"""The real Web Push sender, on `pywebpush`. The only module that imports it."""

from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from velkgram.alerting.domain.push import PushSubscription
from velkgram.alerting.ports.push_sender import PushFailed, PushGone

_GONE_STATUSES = (404, 410)
_TTL_S = 2 * 3600  # a deal alert that is hours old is noise; the push service drops it after this
DEFAULT_HTTP_TIMEOUT_S = 8.0


class PyWebPushSender:
    def __init__(
        self, private_key: str, subject: str, timeout_s: float = DEFAULT_HTTP_TIMEOUT_S
    ) -> None:
        # Keep this a little below the notifier's own timeout, so a thread is not left
        # blocked after the notifier has moved on to the Telegram fallback.
        self._timeout_s = timeout_s
        try:
            self._vapid = Vapid.from_string(private_key)
        except Exception:
            raise ValueError("invalid VAPID private key") from None
        self._subject = subject

    def send(self, subscription: PushSubscription, payload: str) -> None:
        # Errors are raised after the `except` blocks so the library's exception, whose text
        # can hold the endpoint, never ends up in `__context__`.
        gone = False
        failure: str | None = None
        failure_status: int | None = None
        try:
            webpush(
                subscription_info={
                    "endpoint": subscription.endpoint,
                    "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                },
                data=payload,
                vapid_private_key=self._vapid,
                vapid_claims={"sub": self._subject},
                ttl=_TTL_S,
                timeout=self._timeout_s,
            )
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in _GONE_STATUSES:
                gone = True
            else:
                failure = f"status_{status}" if status else "push_error"
                failure_status = status if isinstance(status, int) else None
        except Exception as exc:
            failure = type(exc).__name__
        if gone:
            raise PushGone("gone")
        if failure is not None:
            raise PushFailed(failure, failure_status)
