"""Tables owned by `shared`."""

from sqlalchemy import Column, Integer, MetaData, Table, Text

metadata = MetaData()

state_versions = Table(
    "state_versions",
    metadata,
    Column("name", Text, primary_key=True),
    Column("version", Integer, nullable=False, server_default="0"),
)
