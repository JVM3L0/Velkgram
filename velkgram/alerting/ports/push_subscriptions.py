"""Where Web Push subscriptions are kept (alerting-owned data)."""

from typing import Protocol

from velkgram.alerting.domain.push import PushSubscription


class PushSubscriptionStore(Protocol):
    def add(self, sub: PushSubscription) -> None:
        """Upsert by endpoint, giving it to `sub.user_id`; keeps the newest few per user."""
        ...

    def for_user(self, user_id: int) -> list[PushSubscription]: ...

    def remove(self, user_id: int, endpoint: str) -> bool:
        """Delete the endpoint only when `user_id` owns it; True when a row was removed."""
        ...

    def remove_endpoint(self, endpoint: str) -> None:
        """Delete it whoever owns it (the push service said it is gone)."""
        ...

    def has_endpoint(self, user_id: int, endpoint: str) -> bool: ...
