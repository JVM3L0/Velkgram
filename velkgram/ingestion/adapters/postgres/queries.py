"""Postgres read queries for reporting and the web."""

from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime

from sqlalchemy import Engine, Row, and_, exists, func, select, tuple_

from velkgram.ingestion.adapters.postgres.repository import read_heartbeat, to_message
from velkgram.ingestion.adapters.postgres.tables import message_versions as mv
from velkgram.ingestion.adapters.postgres.tables import messages as m
from velkgram.ingestion.domain.models import Heartbeat
from velkgram.ingestion.ports.queries import DailyCount, MessageText, StoredMessage

_UTC_DAY = func.date(func.timezone("UTC", m.c.date))


class PostgresIngestionQueries:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def daily_message_counts(self, since: date, until: date) -> list[DailyCount]:
        stmt = (
            select(_UTC_DAY.label("day"), m.c.channel_id, func.count().label("n"))
            .where(_UTC_DAY.between(since, until))
            .group_by("day", m.c.channel_id)
            .order_by("day", m.c.channel_id)
        )
        with self._engine.connect() as conn:
            return [DailyCount(r.day, int(r.channel_id), int(r.n)) for r in conn.execute(stmt)]

    def texts_between(self, since: date, until: date) -> Iterator[MessageText]:
        stmt = (
            select(_UTC_DAY.label("day"), m.c.channel_id, m.c.message_id, m.c.text)
            .where(_UTC_DAY.between(since, until))
            .order_by("day", m.c.channel_id, m.c.message_id)
        )
        with self._engine.connect() as conn:
            for r in conn.execute(stmt):
                yield MessageText(r.day, int(r.channel_id), int(r.message_id), str(r.text))

    def heartbeat(self) -> Heartbeat | None:
        return read_heartbeat(self._engine)

    def last_message_at(self, channel_ids: Sequence[int]) -> dict[int, datetime]:
        if not channel_ids:
            return {}
        stmt = (
            select(m.c.channel_id, func.max(m.c.date).label("last"))
            .where(m.c.channel_id.in_(channel_ids))
            .group_by(m.c.channel_id)
        )
        with self._engine.connect() as conn:
            return {int(r.channel_id): r.last.astimezone(UTC) for r in conn.execute(stmt)}

    def iter_stored_messages(self, batch_size: int = 1000) -> Iterator[StoredMessage]:
        after: tuple[datetime, int, int] | None = None
        while True:
            rows = self._page(after, batch_size)
            for r in rows:
                yield StoredMessage(to_message(r), bool(r.deleted), bool(r.sold_out))
            if len(rows) < batch_size:
                return
            last = rows[-1]
            after = (last.date, int(last.channel_id), int(last.message_id))

    def _page(self, after: tuple[datetime, int, int] | None, limit: int) -> list[Row]:
        latest = (
            select(func.max(mv.c.version))
            .where(mv.c.channel_id == m.c.channel_id, mv.c.message_id == m.c.message_id)
            .correlate(m)
            .scalar_subquery()
        )
        stmt = (
            select(
                m.c.channel_id,
                m.c.message_id,
                m.c.date,
                m.c.received_at,
                func.coalesce(mv.c.text, m.c.text).label("text"),
                func.coalesce(mv.c.links, m.c.links).label("links"),
                m.c.fwd_from_channel_id,
                m.c.fwd_from_message_id,
                m.c.grouped_id,
                m.c.has_photo,
                m.c.source,
                m.c.deleted_at.is_not(None).label("deleted"),
                exists(
                    select(1).where(
                        mv.c.channel_id == m.c.channel_id,
                        mv.c.message_id == m.c.message_id,
                        mv.c.sold_out_hint.is_(True),
                    )
                )
                .correlate(m)
                .label("sold_out"),
            )
            .select_from(
                m.outerjoin(
                    mv,
                    and_(
                        mv.c.channel_id == m.c.channel_id,
                        mv.c.message_id == m.c.message_id,
                        mv.c.version == latest,
                    ),
                )
            )
            .order_by(m.c.date, m.c.channel_id, m.c.message_id)
            .limit(limit)
        )
        if after is not None:
            stmt = stmt.where(tuple_(m.c.date, m.c.channel_id, m.c.message_id) > tuple_(*after))
        with self._engine.connect() as conn:
            return list(conn.execute(stmt))
