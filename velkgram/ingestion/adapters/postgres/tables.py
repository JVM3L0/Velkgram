"""Tables owned by `ingestion`."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
)

from velkgram.shared.adapters.postgres.types import CleanText

metadata = MetaData()

messages = Table(
    "messages",
    metadata,
    Column("channel_id", BigInteger, nullable=False),
    Column("message_id", BigInteger, nullable=False),
    Column("date", DateTime(timezone=True), nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False),
    Column("text", CleanText, nullable=False),
    Column("links", CleanText, nullable=False),  # JSON array
    Column("fwd_from_channel_id", BigInteger),
    Column("fwd_from_message_id", BigInteger),
    Column("grouped_id", BigInteger),
    Column("has_photo", Boolean, nullable=False),
    Column("source", CleanText, nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    Column("processed_at", DateTime(timezone=True)),
    PrimaryKeyConstraint("channel_id", "message_id"),
    CheckConstraint("source IN ('live', 'backfill')", name="messages_source_check"),
)
Index("idx_messages_received_at", messages.c.received_at)
Index("idx_messages_date", messages.c.date)

message_versions = Table(
    "message_versions",
    metadata,
    Column("channel_id", BigInteger, nullable=False),
    Column("message_id", BigInteger, nullable=False),
    Column("version", Integer, nullable=False),
    Column("edited_at", DateTime(timezone=True), nullable=False),
    Column("text", CleanText, nullable=False),
    Column("links", CleanText, nullable=False),
    Column("sold_out_hint", Boolean, nullable=False),
    PrimaryKeyConstraint("channel_id", "message_id", "version"),
)

ingestion_cursors = Table(
    "ingestion_cursors",
    metadata,
    Column("channel_id", BigInteger, primary_key=True),
    Column("last_message_id", BigInteger, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

collector_heartbeat = Table(
    "collector_heartbeat",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("last_seen", DateTime(timezone=True), nullable=False),
    Column("connection_state", CleanText, nullable=False),
    Column("fatal_reason", CleanText),
    Column("messages_seen", BigInteger, nullable=False),
    Column("alerts_sent", BigInteger, nullable=False),
    CheckConstraint("id = 1", name="collector_heartbeat_id_check"),
    CheckConstraint(
        "connection_state IN ('connected', 'reconnecting', 'fatal')",
        name="collector_heartbeat_state_check",
    ),
)
