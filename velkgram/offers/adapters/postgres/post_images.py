"""Postgres store for post image URLs. Every write is its own short transaction."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Engine, delete, select
from sqlalchemy.dialects.postgresql import insert

from velkgram.offers.adapters.postgres.tables import post_images as pi
from velkgram.offers.domain.channel_page import PostImage


class PostgresPostImageRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def upsert(self, channel_id: int, images: Sequence[PostImage], now: datetime) -> None:
        if not images:
            return
        # A page can repeat a message; the last picture wins, as with row-by-row upserts.
        latest = {i.message_id: i.url for i in images}
        ins = insert(pi).values(
            [
                {"channel_id": channel_id, "message_id": mid, "url": url, "fetched_at": now}
                for mid, url in latest.items()
            ]
        )
        stmt = ins.on_conflict_do_update(
            index_elements=[pi.c.channel_id, pi.c.message_id],
            set_={"url": ins.excluded.url, "fetched_at": ins.excluded.fetched_at},
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def get(self, channel_id: int, message_id: int) -> str | None:
        stmt = select(pi.c.url).where(pi.c.channel_id == channel_id, pi.c.message_id == message_id)
        with self._engine.connect() as conn:
            value = conn.execute(stmt).scalar_one_or_none()
        return str(value) if value is not None else None

    def purge_before(self, cutoff: datetime) -> int:
        with self._engine.begin() as conn:
            return conn.execute(delete(pi).where(pi.c.fetched_at < cutoff)).rowcount
