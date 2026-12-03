"""The migrated schema must match the union of every module's `MetaData`."""

import warnings

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine

from velkgram.accounts.adapters.postgres.tables import metadata as accounts
from velkgram.alerting.adapters.postgres.tables import metadata as alerting
from velkgram.channels.adapters.postgres.tables import metadata as channels
from velkgram.ingestion.adapters.postgres.tables import metadata as ingestion
from velkgram.offers.adapters.postgres.tables import metadata as offers
from velkgram.shared.adapters.postgres.tables import metadata as shared
from velkgram.wishlist.adapters.postgres.tables import metadata as wishlist

METADATAS = [shared, accounts, channels, wishlist, ingestion, alerting, offers]


def _include_object(
    obj: object, name: str | None, type_: str, reflected: bool, compare_to: object
) -> bool:
    return name != "alembic_version"


def test_migrations_match_the_module_metadata(pg_engine: Engine) -> None:
    with pg_engine.connect() as conn, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ctx = MigrationContext.configure(conn, opts={"include_object": _include_object})
        assert compare_metadata(ctx, METADATAS) == []  # pyright: ignore[reportArgumentType]
