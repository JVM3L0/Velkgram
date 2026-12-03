"""Column types shared by the Postgres tables."""

from typing import Any

from sqlalchemy import Dialect, Text
from sqlalchemy.types import TypeDecorator


def strip_nul(value: str) -> str:
    """Postgres text (and jsonb strings) cannot hold NUL; SQLite and Telegram posts can."""
    return value.replace("\x00", "")


class CleanText(TypeDecorator[str]):
    """`text` that drops NUL bytes on the way in, so one odd post cannot fail a whole write."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> str | None:
        return None if value is None else strip_nul(value)
