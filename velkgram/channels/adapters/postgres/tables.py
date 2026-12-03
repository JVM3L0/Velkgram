"""Tables owned by `channels`."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Identity,
    Integer,
    MetaData,
    Table,
)

from velkgram.shared.adapters.postgres.types import CleanText

metadata = MetaData()

channels = Table(
    "channels",
    metadata,
    Column("id", Integer, Identity(always=False), primary_key=True),
    Column("ref", CleanText, nullable=False, unique=True),
    Column("telegram_id", BigInteger, unique=True),
    Column("name", CleanText),
    Column("status", CleanText, nullable=False),
    Column("error", CleanText),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("silent_after_hours", Integer, nullable=False, server_default="12"),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
