"""Postgres wish repository. Terms are stored as JSON arrays (text)."""

import json

from sqlalchemy import ColumnElement, Engine, Row, delete, func, insert, select, update

from velkgram.shared.adapters.postgres.versions import bump_version
from velkgram.wishlist.adapters.postgres.tables import wishes
from velkgram.wishlist.domain.models import Wish


def _to_wish(row: Row) -> Wish:
    return Wish(
        id=int(row.id),
        name=str(row.name),
        required_terms=tuple(json.loads(row.required_terms)),
        excluded_terms=tuple(json.loads(row.excluded_terms)),
        max_price_cents=int(row.max_price_cents),
        enabled=row.enabled,
        user_id=int(row.user_id),
    )


_COLUMNS = (
    wishes.c.id,
    wishes.c.name,
    wishes.c.required_terms,
    wishes.c.excluded_terms,
    wishes.c.max_price_cents,
    wishes.c.enabled,
    wishes.c.user_id,
)


class PostgresWishRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, w: Wish) -> Wish:
        stmt = (
            insert(wishes)
            .values(
                name=w.name,
                required_terms=json.dumps(w.required_terms),
                excluded_terms=json.dumps(w.excluded_terms),
                max_price_cents=w.max_price_cents,
                enabled=w.enabled,
                user_id=w.user_id,
                created_at=func.now(),
                updated_at=func.now(),
            )
            .returning(wishes.c.id)
        )
        with self._engine.begin() as conn:
            new_id = conn.execute(stmt).scalar_one()
            bump_version(conn, "wishlist")
        return Wish(
            int(new_id),
            w.name,
            w.required_terms,
            w.excluded_terms,
            w.max_price_cents,
            w.enabled,
            w.user_id,
        )

    def update(self, w: Wish) -> None:
        stmt = (
            update(wishes)
            .where(wishes.c.id == w.id)
            .values(
                name=w.name,
                required_terms=json.dumps(w.required_terms),
                excluded_terms=json.dumps(w.excluded_terms),
                max_price_cents=w.max_price_cents,
                enabled=w.enabled,
                updated_at=func.now(),
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
            bump_version(conn, "wishlist")

    def delete(self, id: int) -> None:
        with self._engine.begin() as conn:
            conn.execute(delete(wishes).where(wishes.c.id == id))
            bump_version(conn, "wishlist")

    def get(self, id: int) -> Wish | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(*_COLUMNS).where(wishes.c.id == id)).first()
        return _to_wish(row) if row else None

    def list_all(self) -> list[Wish]:
        return self._many()

    def list_for_user(self, user_id: int) -> list[Wish]:
        return self._many(wishes.c.user_id == user_id)

    def list_enabled(self) -> list[Wish]:
        return self._many(wishes.c.enabled.is_(True))

    def _many(self, *where: ColumnElement[bool]) -> list[Wish]:
        stmt = select(*_COLUMNS).where(*where).order_by(wishes.c.id)
        with self._engine.connect() as conn:
            return [_to_wish(r) for r in conn.execute(stmt)]
