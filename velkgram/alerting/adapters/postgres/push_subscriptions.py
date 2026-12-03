"""Postgres store for Web Push subscriptions."""

from sqlalchemy import Engine, Row, delete, func, select
from sqlalchemy.dialects.postgresql import insert

from velkgram.alerting.adapters.postgres.tables import push_subscriptions as ps
from velkgram.alerting.domain.push import MAX_SUBSCRIPTIONS_PER_USER, PushSubscription


def _to_subscription(row: Row) -> PushSubscription:
    return PushSubscription(
        id=int(row.id),
        user_id=int(row.user_id),
        endpoint=str(row.endpoint),
        p256dh=str(row.p256dh),
        auth=str(row.auth),
        created_at=row.created_at,
    )


class PostgresPushSubscriptionStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, sub: PushSubscription) -> None:
        ins = insert(ps).values(
            user_id=sub.user_id,
            endpoint=sub.endpoint,
            p256dh=sub.p256dh,
            auth=sub.auth,
            created_at=sub.created_at,
        )
        upsert = ins.on_conflict_do_update(
            index_elements=[ps.c.endpoint],
            set_={
                "user_id": ins.excluded.user_id,
                "p256dh": ins.excluded.p256dh,
                "auth": ins.excluded.auth,
                "created_at": ins.excluded.created_at,
            },
        )
        newest = (
            select(ps.c.id)
            .where(ps.c.user_id == sub.user_id)
            .order_by(ps.c.created_at.desc(), ps.c.id.desc())
            .limit(MAX_SUBSCRIPTIONS_PER_USER)
        )
        trim = delete(ps).where(ps.c.user_id == sub.user_id, ps.c.id.not_in(newest))
        with self._engine.begin() as conn:
            # Serialize adds of one user, so the cap holds when two devices subscribe at once.
            conn.execute(
                select(func.pg_advisory_xact_lock(func.hashtextextended(f"push:{sub.user_id}", 0)))
            )
            conn.execute(upsert)
            conn.execute(trim)

    def for_user(self, user_id: int) -> list[PushSubscription]:
        stmt = select(ps).where(ps.c.user_id == user_id).order_by(ps.c.id)
        with self._engine.connect() as conn:
            return [_to_subscription(r) for r in conn.execute(stmt)]

    def remove(self, user_id: int, endpoint: str) -> bool:
        stmt = delete(ps).where(ps.c.user_id == user_id, ps.c.endpoint == endpoint)
        with self._engine.begin() as conn:
            return conn.execute(stmt).rowcount > 0

    def remove_endpoint(self, endpoint: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(delete(ps).where(ps.c.endpoint == endpoint))

    def has_endpoint(self, user_id: int, endpoint: str) -> bool:
        stmt = select(1).where(ps.c.user_id == user_id, ps.c.endpoint == endpoint)
        with self._engine.connect() as conn:
            return conn.execute(stmt).first() is not None
