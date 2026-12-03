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
    Text,
)

metadata = MetaData()

channels = Table(
    "channels",
    metadata,
    Column("id", Integer, Identity(always=False), primary_key=True),
    Column("ref", Text, nullable=False, unique=True),
    Column("telegram_id", BigInteger, unique=True),
    Column("name", Text),
    Column("status", Text, nullable=False),
    Column("error", Text),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("silent_after_hours", Integer, nullable=False, server_default="12"),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
