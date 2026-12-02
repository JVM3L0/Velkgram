"""SQLite store for Web Push subscriptions."""

import sqlite3

from velkgram.alerting.adapters.sqlite.repository import from_iso, to_iso
from velkgram.alerting.domain.push import MAX_SUBSCRIPTIONS_PER_USER, PushSubscription
from velkgram.shared.db import transaction


def _to_subscription(row: sqlite3.Row) -> PushSubscription:
    return PushSubscription(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        endpoint=str(row["endpoint"]),
        p256dh=str(row["p256dh"]),
        auth=str(row["auth"]),
        created_at=from_iso(str(row["created_at"])),
    )


class SqlitePushSubscriptionStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, sub: PushSubscription) -> None:
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO push_subscriptions (user_id, endpoint, p256dh, auth, created_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(endpoint) DO UPDATE SET user_id = excluded.user_id, "
                "p256dh = excluded.p256dh, auth = excluded.auth, "
                "created_at = excluded.created_at",
                (sub.user_id, sub.endpoint, sub.p256dh, sub.auth, to_iso(sub.created_at)),
            )
            self._conn.execute(
                "DELETE FROM push_subscriptions WHERE user_id = ? AND id NOT IN ("
                "SELECT id FROM push_subscriptions WHERE user_id = ? "
                "ORDER BY created_at DESC, id DESC LIMIT ?)",
                (sub.user_id, sub.user_id, MAX_SUBSCRIPTIONS_PER_USER),
            )

    def for_user(self, user_id: int) -> list[PushSubscription]:
        rows = self._conn.execute(
            "SELECT id, user_id, endpoint, p256dh, auth, created_at "
            "FROM push_subscriptions WHERE user_id = ? ORDER BY id",
            (user_id,),
        ).fetchall()
        return [_to_subscription(row) for row in rows]

    def remove(self, user_id: int, endpoint: str) -> bool:
        with transaction(self._conn):
            cursor = self._conn.execute(
                "DELETE FROM push_subscriptions WHERE user_id = ? AND endpoint = ?",
                (user_id, endpoint),
            )
        return cursor.rowcount > 0

    def remove_endpoint(self, endpoint: str) -> None:
        with transaction(self._conn):
            self._conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))

    def has_endpoint(self, user_id: int, endpoint: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM push_subscriptions WHERE user_id = ? AND endpoint = ?",
            (user_id, endpoint),
        ).fetchone()
        return row is not None
