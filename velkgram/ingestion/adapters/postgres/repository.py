"""Postgres message repository. Datetimes are `timestamptz`."""

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Literal, cast

from sqlalchemy import Engine, Row, delete, exists, func, insert, literal, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from velkgram.ingestion.adapters.postgres.tables import (
    collector_heartbeat,
    ingestion_cursors,
    message_versions,
    messages,
)
from velkgram.ingestion.domain.models import ConnectionState, Heartbeat
from velkgram.shared.adapters.postgres.types import CleanText
from velkgram.shared.events import MessageData
from velkgram.shared.ports import Clock

_MESSAGE_COLUMNS = (
    messages.c.channel_id,
    messages.c.message_id,
    messages.c.date,
    messages.c.received_at,
    messages.c.text,
    messages.c.links,
    messages.c.fwd_from_channel_id,
    messages.c.fwd_from_message_id,
    messages.c.grouped_id,
    messages.c.has_photo,
    messages.c.source,
)


def to_message(row: Row) -> MessageData:
    return MessageData(
        channel_id=int(row.channel_id),
        message_id=int(row.message_id),
        date=row.date,
        received_at=row.received_at,
        text=str(row.text),
        links=tuple(json.loads(row.links)),
        fwd_from_channel_id=row.fwd_from_channel_id,
        fwd_from_message_id=row.fwd_from_message_id,
        grouped_id=row.grouped_id,
        has_photo=row.has_photo,
        source=cast(Literal["live", "backfill"], row.source),
    )


def read_heartbeat(engine: Engine) -> Heartbeat | None:
    with engine.connect() as conn:
        row = conn.execute(select(collector_heartbeat).where(collector_heartbeat.c.id == 1)).first()
    if row is None:
        return None
    return Heartbeat(
        last_seen=row.last_seen,
        connection_state=cast(ConnectionState, row.connection_state),
        fatal_reason=row.fatal_reason,
        messages_seen=int(row.messages_seen),
        alerts_sent=int(row.alerts_sent),
    )


class PostgresMessageRepository:
    def __init__(self, engine: Engine, clock: Clock) -> None:
        self._engine = engine
        self._clock = clock

    def add(self, m: MessageData) -> bool:
        stmt = (
            pg_insert(messages)
            .values(
                channel_id=m.channel_id,
                message_id=m.message_id,
                date=m.date,
                received_at=m.received_at,
                text=m.text,
                links=json.dumps(m.links),
                fwd_from_channel_id=m.fwd_from_channel_id,
                fwd_from_message_id=m.fwd_from_message_id,
                grouped_id=m.grouped_id,
                has_photo=m.has_photo,
                source=m.source,
            )
            .on_conflict_do_nothing()
            .returning(messages.c.message_id)
        )
        # INSERT's rowcount is -1 in SQLAlchemy 2.x; RETURNING yields a row only when inserted.
        with self._engine.begin() as conn:
            return conn.execute(stmt).first() is not None

    def add_version(self, m: MessageData, edited_at: datetime, sold_out_hint: bool) -> int:
        select_stmt = select(
            literal(m.channel_id),
            literal(m.message_id),
            func.coalesce(func.max(message_versions.c.version), 0) + 1,
            literal(edited_at),
            literal(m.text, CleanText),
            literal(json.dumps(m.links), CleanText),
            literal(sold_out_hint),
        ).where(
            message_versions.c.channel_id == m.channel_id,
            message_versions.c.message_id == m.message_id,
        )
        stmt = (
            insert(message_versions)
            .from_select(
                [
                    "channel_id",
                    "message_id",
                    "version",
                    "edited_at",
                    "text",
                    "links",
                    "sold_out_hint",
                ],
                select_stmt,
            )
            .returning(message_versions.c.version)
        )
        with self._engine.begin() as conn:
            # Two editors of one message must not both read the same MAX(version).
            conn.execute(
                select(
                    func.pg_advisory_xact_lock(
                        func.hashtextextended(f"{m.channel_id}:{m.message_id}", 0)
                    )
                )
            )
            return int(conn.execute(stmt).scalar_one())

    def mark_deleted(self, channel_id: int, message_ids: Sequence[int], at: datetime) -> None:
        if not message_ids:
            return
        stmt = (
            update(messages)
            .where(messages.c.channel_id == channel_id, messages.c.message_id.in_(message_ids))
            .values(deleted_at=at)
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def mark_processed(self, channel_id: int, message_id: int, at: datetime) -> None:
        stmt = (
            update(messages)
            .where(messages.c.channel_id == channel_id, messages.c.message_id == message_id)
            .values(processed_at=at)
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def list_unprocessed_since(self, since: datetime) -> list[MessageData]:
        stmt = (
            select(*_MESSAGE_COLUMNS)
            .where(
                messages.c.processed_at.is_(None),
                messages.c.deleted_at.is_(None),
                messages.c.received_at >= since,
            )
            .order_by(messages.c.received_at, messages.c.channel_id, messages.c.message_id)
        )
        with self._engine.connect() as conn:
            return [to_message(r) for r in conn.execute(stmt)]

    def get(self, channel_id: int, message_id: int) -> MessageData | None:
        stmt = select(*_MESSAGE_COLUMNS).where(
            messages.c.channel_id == channel_id, messages.c.message_id == message_id
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return to_message(row) if row else None

    def get_cursor(self, channel_id: int) -> int | None:
        stmt = select(ingestion_cursors.c.last_message_id).where(
            ingestion_cursors.c.channel_id == channel_id
        )
        with self._engine.connect() as conn:
            value = conn.execute(stmt).scalar_one_or_none()
        return None if value is None else int(value)

    def set_cursor(self, channel_id: int, last_message_id: int) -> None:
        ins = pg_insert(ingestion_cursors).values(
            channel_id=channel_id,
            last_message_id=last_message_id,
            updated_at=self._clock.now(),
        )
        stmt = ins.on_conflict_do_update(
            index_elements=[ingestion_cursors.c.channel_id],
            set_={
                "last_message_id": func.greatest(
                    ingestion_cursors.c.last_message_id, ins.excluded.last_message_id
                ),
                "updated_at": ins.excluded.updated_at,
            },
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def purge_text_before(self, cutoff: datetime) -> int:
        clear = (
            update(messages).where(messages.c.date < cutoff, messages.c.text != "").values(text="")
        )
        old_versions = delete(message_versions).where(
            exists(
                select(1).where(
                    messages.c.channel_id == message_versions.c.channel_id,
                    messages.c.message_id == message_versions.c.message_id,
                    messages.c.date < cutoff,
                )
            )
        )
        with self._engine.begin() as conn:
            cleared = conn.execute(clear).rowcount
            conn.execute(old_versions)
        return cleared

    def write_heartbeat(self, h: Heartbeat) -> None:
        ins = pg_insert(collector_heartbeat).values(
            id=1,
            last_seen=h.last_seen,
            connection_state=h.connection_state,
            fatal_reason=h.fatal_reason,
            messages_seen=h.messages_seen,
            alerts_sent=h.alerts_sent,
        )
        stmt = ins.on_conflict_do_update(
            index_elements=[collector_heartbeat.c.id],
            set_={
                "last_seen": ins.excluded.last_seen,
                "connection_state": ins.excluded.connection_state,
                "fatal_reason": ins.excluded.fatal_reason,
                "messages_seen": ins.excluded.messages_seen,
                "alerts_sent": ins.excluded.alerts_sent,
            },
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def read_heartbeat(self) -> Heartbeat | None:
        return read_heartbeat(self._engine)
