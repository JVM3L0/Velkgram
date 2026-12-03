"""Postgres alert repository. Datetimes are `timestamptz`."""

from dataclasses import replace
from datetime import datetime

from sqlalchemy import ColumnElement, Engine, Row, and_, insert, or_, select, update

from velkgram.alerting.adapters.postgres.tables import alert_suppressions, alerts
from velkgram.alerting.domain.models import Alert, AlertKind, AlertStatus, SuppressionRule

COLUMNS = tuple(c for c in alerts.c)


def to_alert(row: Row) -> Alert:
    return Alert(
        id=int(row.id),
        wish_id=int(row.wish_id),
        channel_id=int(row.channel_id),
        message_id=int(row.message_id),
        price_cents=row.price_cents,
        price_unknown=row.price_unknown,
        dedup_keys=tuple(str(row.dedup_key).split()),
        status=AlertStatus(row.status),
        attempts=int(row.attempts),
        delayed_minutes=row.delayed_minutes,
        created_at=row.created_at,
        sent_at=row.sent_at,
        latency_telegram_ms=int(row.latency_telegram_ms),
        latency_internal_ms=int(row.latency_internal_ms),
        last_error=row.last_error,
        kind=AlertKind(row.kind),
        over_max=row.over_max,
        offer_channel_id=row.offer_channel_id,
        offer_message_id=row.offer_message_id,
        payload=row.payload,
    )


def _values(a: Alert) -> dict[str, object]:
    return {
        "wish_id": a.wish_id,
        "channel_id": a.channel_id,
        "message_id": a.message_id,
        "price_cents": a.price_cents,
        "price_unknown": a.price_unknown,
        "dedup_key": " ".join(a.dedup_keys),
        "status": a.status.value,
        "attempts": a.attempts,
        "delayed_minutes": a.delayed_minutes,
        "created_at": a.created_at,
        "sent_at": a.sent_at,
        "latency_telegram_ms": a.latency_telegram_ms,
        "latency_internal_ms": a.latency_internal_ms,
        "last_error": a.last_error,
        "kind": a.kind.value,
        "over_max": a.over_max,
        "offer_channel_id": a.offer_channel_id,
        "offer_message_id": a.offer_message_id,
        "payload": a.payload,
    }


class PostgresAlertRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def _select(self, where: ColumnElement[bool]) -> list[Alert]:
        stmt = select(*COLUMNS).where(where).order_by(alerts.c.created_at, alerts.c.id)
        with self._engine.connect() as conn:
            return [to_alert(r) for r in conn.execute(stmt)]

    def add(self, a: Alert) -> Alert:
        stmt = insert(alerts).values(**_values(a)).returning(alerts.c.id)
        with self._engine.begin() as conn:
            new_id = conn.execute(stmt).scalar_one()
        return replace(a, id=int(new_id))

    def update(self, a: Alert) -> None:
        with self._engine.begin() as conn:
            conn.execute(update(alerts).where(alerts.c.id == a.id).values(**_values(a)))

    def add_suppression(
        self,
        channel_id: int,
        message_id: int,
        wish_id: int,
        rule: SuppressionRule,
        matched_alert_id: int,
        at: datetime,
    ) -> None:
        stmt = insert(alert_suppressions).values(
            channel_id=channel_id,
            message_id=message_id,
            wish_id=wish_id,
            rule=rule.value,
            matched_alert_id=matched_alert_id,
            created_at=at,
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def list_since(self, since: datetime) -> list[Alert]:
        return self._select(alerts.c.created_at >= since)

    def list_retryable(self, since: datetime, stuck_before: datetime) -> list[Alert]:
        return self._select(
            or_(
                and_(alerts.c.status == "failed", alerts.c.created_at >= since),
                and_(alerts.c.status == "pending", alerts.c.created_at < stuck_before),
            )
        )

    def list_failed_before(self, before: datetime) -> list[Alert]:
        return self._select(and_(alerts.c.status == "failed", alerts.c.created_at < before))

    def has_alert_for_message(self, channel_id: int, message_id: int) -> bool:
        stmt = (
            select(1)
            .where(
                alerts.c.channel_id == channel_id,
                alerts.c.message_id == message_id,
                alerts.c.kind == "offer",
            )
            .limit(1)
        )
        with self._engine.connect() as conn:
            return conn.execute(stmt).first() is not None
