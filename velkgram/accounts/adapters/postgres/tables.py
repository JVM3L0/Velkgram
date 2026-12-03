"""Tables owned by `accounts`."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    func,
)

from velkgram.shared.adapters.postgres.types import CleanText

metadata = MetaData()

users = Table(
    "users",
    metadata,
    Column("id", Integer, Identity(always=False), primary_key=True),
    Column("username", CleanText, nullable=False),
    Column("password_hash", CleanText, nullable=False),
    Column("role", CleanText, nullable=False),
    Column("telegram_chat_id", BigInteger),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("role IN ('admin', 'user')", name="users_role_check"),
)
Index("ux_users_username_lower", func.lower(users.c.username), unique=True)
