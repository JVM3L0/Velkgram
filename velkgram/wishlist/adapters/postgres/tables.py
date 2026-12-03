"""Tables owned by `wishlist`."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
)

metadata = MetaData()

wishes = Table(
    "wishes",
    metadata,
    Column("id", Integer, Identity(always=False), primary_key=True),
    Column("name", Text, nullable=False),
    Column("required_terms", Text, nullable=False),  # JSON array
    Column("excluded_terms", Text, nullable=False),  # JSON array
    Column("max_price_cents", BigInteger, nullable=False),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("user_id", Integer, nullable=False, server_default="1"),
)
Index("idx_wishes_user", wishes.c.user_id)
