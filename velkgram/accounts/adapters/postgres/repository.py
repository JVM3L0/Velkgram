"""Postgres user repository. Every write is its own short transaction."""

from psycopg.errors import UniqueViolation
from sqlalchemy import Engine, Row, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from velkgram.accounts.adapters.postgres.tables import users
from velkgram.accounts.domain.models import Role, User


def _to_user(row: Row) -> User:
    return User(
        id=int(row.id),
        username=row.username,
        password_hash=row.password_hash,
        role=Role(row.role),
        telegram_chat_id=row.telegram_chat_id,
        enabled=row.enabled,
        created_at=row.created_at,
    )


class PostgresUserRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, u: User) -> User:
        stmt = (
            insert(users)
            .values(
                username=u.username,
                password_hash=u.password_hash,
                role=u.role.value,
                telegram_chat_id=u.telegram_chat_id,
                enabled=u.enabled,
                created_at=u.created_at,
            )
            .returning(*users.c)
        )
        try:
            with self._engine.begin() as conn:
                row = conn.execute(stmt).one()
        except IntegrityError as e:
            if isinstance(e.orig, UniqueViolation):
                raise ValueError("username already exists") from e
            raise
        return _to_user(row)

    def update(self, u: User) -> None:
        stmt = (
            update(users)
            .where(users.c.id == u.id)
            .values(
                password_hash=u.password_hash,
                role=u.role.value,
                telegram_chat_id=u.telegram_chat_id,
                enabled=u.enabled,
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def get(self, id: int) -> User | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(users).where(users.c.id == id)).first()
        return _to_user(row) if row is not None else None

    def get_by_username(self, username: str) -> User | None:
        stmt = select(users).where(func.lower(users.c.username) == username.lower())
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return _to_user(row) if row is not None else None

    def list_all(self) -> list[User]:
        with self._engine.connect() as conn:
            return [_to_user(r) for r in conn.execute(select(users).order_by(users.c.id))]
