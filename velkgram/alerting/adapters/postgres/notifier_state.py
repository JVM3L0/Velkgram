"""Postgres notifier state store (single row, id = 1)."""

from datetime import datetime

from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.postgresql import insert

from velkgram.alerting.adapters.postgres.tables import notifier_state as ns
from velkgram.alerting.ports.notifier_state import NotifierStatus


class PostgresNotifierStateStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def set(self, status: NotifierStatus, detail: str | None, at: datetime) -> None:
        ins = insert(ns).values(id=1, status=str(status), detail=detail, updated_at=at)
        stmt = ins.on_conflict_do_update(
            index_elements=[ns.c.id],
            set_={
                "status": ins.excluded.status,
                "detail": ins.excluded.detail,
                "updated_at": ins.excluded.updated_at,
            },
            where=(ns.c.status.is_distinct_from(ins.excluded.status))
            | (ns.c.detail.is_distinct_from(ins.excluded.detail)),
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def get(self) -> tuple[NotifierStatus, str | None, datetime] | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(ns.c.status, ns.c.detail, ns.c.updated_at)).first()
        if row is None:
            return None
        return NotifierStatus(row.status), row.detail, row.updated_at

    def set_chat_id(self, chat_id: int) -> None:
        with self._engine.begin() as conn:
            conn.execute(update(ns).where(ns.c.id == 1).values(chat_id=chat_id))

    def get_chat_id(self) -> int | None:
        with self._engine.connect() as conn:
            value = conn.execute(select(ns.c.chat_id).where(ns.c.id == 1)).scalar_one_or_none()
        return None if value is None else int(value)
