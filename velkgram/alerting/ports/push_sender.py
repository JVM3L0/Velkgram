"""Sends one Web Push message to one subscription (blocking: callers use a thread)."""

from typing import Protocol

from velkgram.alerting.domain.push import PushSubscription


class PushGone(Exception):
    """The push service says the subscription no longer exists (HTTP 404 or 410)."""


class PushFailed(Exception):
    """Any other delivery failure. The text never contains subscription data."""


class PushSender(Protocol):
    def send(self, subscription: PushSubscription, payload: str) -> None:
        """Raise `PushGone` or `PushFailed`; never anything that carries the endpoint."""
        ...
