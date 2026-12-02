"""Alert notifier that delivers to the user's Web Push subscriptions."""

import asyncio
import logging
from typing import Literal

from velkgram.alerting.domain.models import AlertMessage
from velkgram.alerting.domain.push import PushSubscription, is_allowed_endpoint, push_payload
from velkgram.alerting.ports.active_users import ActiveUsers
from velkgram.alerting.ports.notifier import NotConfigured, NotifierError
from velkgram.alerting.ports.push_sender import PushFailed, PushGone, PushSender
from velkgram.alerting.ports.push_subscriptions import PushSubscriptionStore

log = logging.getLogger(__name__)

SEND_TIMEOUT_S = 10.0

_Result = Literal["ok", "gone", "failed"]


class WebPushNotifier:
    """Sends to every device of the alert's user.

    Never logs or raises anything that contains an endpoint or key: both are secrets.
    """

    def __init__(
        self,
        sender: PushSender,
        store: PushSubscriptionStore,
        users: ActiveUsers,
        timeout_s: float = SEND_TIMEOUT_S,
    ) -> None:
        self._sender = sender
        self._store = store
        self._users = users
        self._timeout_s = timeout_s
        self.attempt_timeout = timeout_s  # read by `send_with_retry`

    async def notify(self, message: AlertMessage) -> None:
        # Same rule as the Telegram router: a disabled or removed user gets nothing, even from
        # an alert that was stored before the account was disabled. The rows stay for later.
        if not self._users.is_active(message.user_id):
            raise NotConfigured("user_inactive")
        devices: list[PushSubscription] = []
        for sub in self._store.for_user(message.user_id):
            if is_allowed_endpoint(sub.endpoint):
                devices.append(sub)
            else:  # never call a host that is not a push service, even if the row says so
                self._store.remove_endpoint(sub.endpoint)
        if not devices:
            raise NotConfigured("no_subscription")
        payload = push_payload(message)
        results = await asyncio.gather(*(self._send_one(sub, payload) for sub in devices))
        for sub, result in zip(devices, results, strict=True):
            if result == "gone":
                self._store.remove_endpoint(sub.endpoint)
        if "ok" not in results:
            log.warning("push_failed", extra={"user_id": message.user_id, "devices": len(devices)})
            raise NotifierError("push_failed")

    async def notify_system(self, text: str) -> None:
        """System messages stay on the bot's own chat."""

    async def _send_one(self, sub: PushSubscription, payload: str) -> _Result:
        try:
            async with asyncio.timeout(self._timeout_s):
                await asyncio.to_thread(self._sender.send, sub, payload)
        except PushGone:
            return "gone"
        except Exception as exc:  # includes TimeoutError; never log the text of the error
            status = exc.status if isinstance(exc, PushFailed) else None
            log.warning("push_device_failed", extra={"error": type(exc).__name__, "status": status})
            return "failed"
        return "ok"
