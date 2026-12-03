"""Tables owned by `shared`."""

from sqlalchemy import Column, Integer, MetaData, Table

from velkgram.shared.adapters.postgres.types import CleanText

metadata = MetaData()

state_versions = Table(
    "state_versions",
    metadata,
    Column("name", CleanText, primary_key=True),
    Column("version", Integer, nullable=False, server_default="0"),
)
