"""Postgres read queries for reporting and the web. "Day" is the UTC date of `created_at`."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import ColumnElement, Engine, func, select, tuple_

from velkgram.alerting.adapters.postgres.repository import COLUMNS, to_alert
from velkgram.alerting.adapters.postgres.tables import alert_suppressions as sup
from velkgram.alerting.adapters.postgres.tables import alerts
from velkgram.alerting.domain.models import Alert, SuppressionRule
from velkgram.alerting.ports.queries import DailyAlerts, DailySuppressions, LatencySample


def _bounds(since: date, until: date) -> tuple[datetime, datetime]:
    """Half-open [start of `since`, start of day after `until`) in UTC, index friendly."""
    return (
        datetime.combine(since, time.min, tzinfo=UTC),
        datetime.combine(until + timedelta(days=1), time.min, tzinfo=UTC),
    )


def _day(column: ColumnElement[datetime]) -> ColumnElement[date]:
    return func.date(func.timezone("UTC", column))


class PostgresAlertQueries:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def history(
        self,
        limit: int,
        offset: int,
        wish_ids: Sequence[int] | None = None,
        before: tuple[datetime, int] | None = None,
    ) -> list[Alert]:
        stmt = select(*COLUMNS).order_by(alerts.c.created_at.desc(), alerts.c.id.desc())
        if before is not None:
            stmt = stmt.where(tuple_(alerts.c.created_at, alerts.c.id) < tuple_(*before))
        if wish_ids is not None:
            if not wish_ids:
                return []
            stmt = stmt.where(alerts.c.wish_id.in_(wish_ids))
        with self._engine.connect() as conn:
            return [to_alert(r) for r in conn.execute(stmt.limit(limit).offset(offset))]

    def recent_failures(self, limit: int) -> list[Alert]:
        stmt = (
            select(*COLUMNS)
            .where(alerts.c.status.in_(("failed", "expired")))
            .order_by(alerts.c.created_at.desc(), alerts.c.id.desc())
            .limit(limit)
        )
        with self._engine.connect() as conn:
            return [to_alert(r) for r in conn.execute(stmt)]

    def daily_alert_counts(self, since: date, until: date) -> list[DailyAlerts]:
        start, end = _bounds(since, until)
        day = _day(alerts.c.created_at).label("day")
        stmt = (
            select(
                day,
                alerts.c.channel_id,
                func.count().label("n"),
                func.count().filter(alerts.c.status.in_(("failed", "expired"))).label("failures"),
            )
            .where(alerts.c.created_at >= start, alerts.c.created_at < end)
            .group_by("day", alerts.c.channel_id)
            .order_by("day", alerts.c.channel_id)
        )
        with self._engine.connect() as conn:
            return [
                DailyAlerts(r.day, int(r.channel_id), int(r.n), int(r.failures))
                for r in conn.execute(stmt)
            ]

    def daily_suppressions(self, since: date, until: date) -> list[DailySuppressions]:
        start, end = _bounds(since, until)
        day = _day(sup.c.created_at).label("day")
        stmt = (
            select(day, sup.c.channel_id, sup.c.rule, func.count().label("n"))
            .where(sup.c.created_at >= start, sup.c.created_at < end)
            .group_by("day", sup.c.channel_id, sup.c.rule)
            .order_by("day", sup.c.channel_id, sup.c.rule)
        )
        with self._engine.connect() as conn:
            return [
                DailySuppressions(r.day, int(r.channel_id), SuppressionRule(r.rule), int(r.n))
                for r in conn.execute(stmt)
            ]

    def suppressed_messages(self, since: date, until: date) -> set[tuple[int, int]]:
        start, end = _bounds(since, until)
        stmt = (
            select(sup.c.channel_id, sup.c.message_id)
            .where(sup.c.created_at >= start, sup.c.created_at < end)
            .distinct()
        )
        with self._engine.connect() as conn:
            return {(int(r.channel_id), int(r.message_id)) for r in conn.execute(stmt)}

    def latency_samples(self, since: date, until: date) -> list[LatencySample]:
        start, end = _bounds(since, until)
        stmt = (
            select(
                _day(alerts.c.created_at).label("day"),
                alerts.c.channel_id,
                alerts.c.latency_telegram_ms,
                alerts.c.latency_internal_ms,
            )
            .where(
                alerts.c.created_at >= start, alerts.c.created_at < end, alerts.c.kind == "offer"
            )
            .order_by(alerts.c.created_at, alerts.c.id)
        )
        with self._engine.connect() as conn:
            return [
                LatencySample(
                    r.day,
                    int(r.channel_id),
                    int(r.latency_telegram_ms),
                    int(r.latency_internal_ms),
                )
                for r in conn.execute(stmt)
            ]
