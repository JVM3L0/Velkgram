from dataclasses import replace

from velkgram.alerting.domain.push import MAX_SUBSCRIPTIONS_PER_USER, PushSubscription


class InMemoryPushSubscriptionStore:
    def __init__(self) -> None:
        self._rows: dict[str, PushSubscription] = {}  # by endpoint
        self._next_id = 1

    def add(self, sub: PushSubscription) -> None:
        current = self._rows.get(sub.endpoint)
        row_id = current.id if current is not None else self._next_id
        if current is None:
            self._next_id += 1
        self._rows[sub.endpoint] = replace(sub, id=row_id)
        mine = sorted(self.for_user(sub.user_id), key=lambda s: (s.created_at, s.id or 0))
        for old in mine[: max(0, len(mine) - MAX_SUBSCRIPTIONS_PER_USER)]:
            del self._rows[old.endpoint]

    def for_user(self, user_id: int) -> list[PushSubscription]:
        rows = [s for s in self._rows.values() if s.user_id == user_id]
        return sorted(rows, key=lambda s: s.id or 0)

    def remove(self, user_id: int, endpoint: str) -> bool:
        current = self._rows.get(endpoint)
        if current is None or current.user_id != user_id:
            return False
        del self._rows[endpoint]
        return True

    def remove_endpoint(self, endpoint: str) -> None:
        self._rows.pop(endpoint, None)

    def has_endpoint(self, user_id: int, endpoint: str) -> bool:
        current = self._rows.get(endpoint)
        return current is not None and current.user_id == user_id
