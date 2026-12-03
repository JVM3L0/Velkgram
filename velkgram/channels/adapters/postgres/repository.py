"""Postgres channel repository. Each write and its version bump share one transaction."""

from sqlalchemy import ColumnElement, Engine, Row, delete, insert, select, update

from velkgram.channels.adapters.postgres.tables import channels
from velkgram.channels.domain.models import Channel, ChannelStatus
from velkgram.shared.adapters.postgres.versions import bump_version


def _to_channel(row: Row) -> Channel:
    return Channel(
        id=int(row.id),
        ref=str(row.ref),
        telegram_id=None if row.telegram_id is None else int(row.telegram_id),
        name=row.name,
        status=ChannelStatus(row.status),
        error=row.error,
        enabled=row.enabled,
        silent_after_hours=int(row.silent_after_hours),
        created_at=row.created_at,
    )


class PostgresChannelRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, c: Channel) -> Channel:
        stmt = (
            insert(channels)
            .values(
                ref=c.ref,
                telegram_id=c.telegram_id,
                name=c.name,
                status=c.status.value,
                error=c.error,
                enabled=c.enabled,
                silent_after_hours=c.silent_after_hours,
                created_at=c.created_at,
            )
            .returning(*channels.c)
        )
        with self._engine.begin() as conn:
            row = conn.execute(stmt).one()
            bump_version(conn, "channels")
        return _to_channel(row)

    def update(self, c: Channel) -> None:
        stmt = (
            update(channels)
            .where(channels.c.id == c.id)
            .values(
                ref=c.ref,
                telegram_id=c.telegram_id,
                name=c.name,
                status=c.status.value,
                error=c.error,
                enabled=c.enabled,
                silent_after_hours=c.silent_after_hours,
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
            bump_version(conn, "channels")

    def delete(self, id: int) -> None:
        with self._engine.begin() as conn:
            conn.execute(delete(channels).where(channels.c.id == id))
            bump_version(conn, "channels")

    def get(self, id: int) -> Channel | None:
        return self._one(channels.c.id == id)

    def get_by_ref(self, ref: str) -> Channel | None:
        return self._one(channels.c.ref == ref)

    def list_all(self) -> list[Channel]:
        return self._many()

    def list_enabled_active(self) -> list[Channel]:
        return self._many(channels.c.enabled.is_(True), channels.c.status == "active")

    def list_pending(self) -> list[Channel]:
        return self._many(channels.c.status == "pending")

    def _one(self, where: ColumnElement[bool]) -> Channel | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(channels).where(where)).first()
        return _to_channel(row) if row else None

    def _many(self, *where: ColumnElement[bool]) -> list[Channel]:
        stmt = select(channels).where(*where).order_by(channels.c.id)
        with self._engine.connect() as conn:
            return [_to_channel(r) for r in conn.execute(stmt)]
