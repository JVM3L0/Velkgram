"""The real Web Push sender, on `pywebpush`. The only module that imports it."""

from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from velkgram.alerting.domain.push import PushSubscription
from velkgram.alerting.ports.push_sender import PushFailed, PushGone

_GONE_STATUSES = (404, 410)
_TTL_S = 24 * 3600  # a stale alert must not pop up the next morning
_HTTP_TIMEOUT_S = 8.0


class PyWebPushSender:
    def __init__(self, private_key: str, subject: str) -> None:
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
                timeout=_HTTP_TIMEOUT_S,
            )
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in _GONE_STATUSES:
                gone = True
            else:
                failure = f"status_{status}" if status else "push_error"
        except Exception as exc:
            failure = type(exc).__name__
        if gone:
            raise PushGone("gone")
        if failure is not None:
            raise PushFailed(failure)
