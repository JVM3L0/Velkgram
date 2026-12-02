"""Sends one Web Push message to one subscription (blocking: callers use a thread)."""

from typing import Protocol

from velkgram.alerting.domain.push import PushSubscription


class PushGone(Exception):
    """The push service says the subscription no longer exists (HTTP 404 or 410)."""


class PushFailed(Exception):
    """Any other delivery failure. The text never contains subscription data.

    `status` is the push service's HTTP status when it answered, so a 401/403 (for example
    after the VAPID keys changed) can be told apart from an outage in the logs.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class PushSender(Protocol):
    def send(self, subscription: PushSubscription, payload: str) -> None:
        """Raise `PushGone` or `PushFailed`; never anything that carries the endpoint."""
        ...
