"""Push first, Telegram as the fallback: an alert is never lost to a missing or dead device."""

import logging

from velkgram.alerting.domain.models import AlertMessage
from velkgram.alerting.ports.notifier import NotConfigured, Notifier
from velkgram.alerting.services.notify import attempt_budget

log = logging.getLogger(__name__)


class FanOutNotifier:
    def __init__(self, telegram: Notifier, push: Notifier) -> None:
        self._telegram = telegram
        self._push = push
        # `send_with_retry` reads this: a slow push must still leave time for the fallback.
        self.attempt_timeout = attempt_budget(push) + attempt_budget(telegram)

    async def notify(self, message: AlertMessage) -> None:
        # Telegram runs after the `except` blocks so its errors do not chain onto push ones.
        fall_back = False
        try:
            await self._push.notify(message)
        except NotConfigured:
            fall_back = True  # no device: the normal case for a Telegram-only user
        except Exception as exc:  # a push failure, even a bug, must never block Telegram
            log.warning(
                "push_fallback_to_telegram",
                extra={"user_id": message.user_id, "error": type(exc).__name__},
            )
            fall_back = True
        if fall_back:
            await self._telegram.notify(message)

    async def notify_system(self, text: str) -> None:
        await self._telegram.notify_system(text)
