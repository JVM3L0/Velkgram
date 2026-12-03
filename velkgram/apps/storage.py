"""The one place that picks storage adapters: Postgres when DATABASE_URL is set, else SQLite.

Apps and web routers hold a `Database` (a SQLite connection or the Postgres engine) and build
repositories through the functions below. Remove the SQLite branches here when SQLite leaves.
"""

import sqlite3

from psycopg.errors import UndefinedTable
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError, ProgrammingError

from velkgram.accounts import UserRepository
from velkgram.accounts.adapters.postgres.repository import PostgresUserRepository
from velkgram.accounts.adapters.sqlite.repository import SqliteUserRepository
from velkgram.alerting import AlertQueries, AlertRepository
from velkgram.alerting.adapters.postgres.notifier_state import PostgresNotifierStateStore
from velkgram.alerting.adapters.postgres.push_subscriptions import PostgresPushSubscriptionStore
from velkgram.alerting.adapters.postgres.queries import PostgresAlertQueries
from velkgram.alerting.adapters.postgres.repository import PostgresAlertRepository
from velkgram.alerting.adapters.sqlite.notifier_state import SqliteNotifierStateStore
from velkgram.alerting.adapters.sqlite.push_subscriptions import SqlitePushSubscriptionStore
from velkgram.alerting.adapters.sqlite.queries import SqliteAlertQueries
from velkgram.alerting.adapters.sqlite.repository import SqliteAlertRepository
from velkgram.alerting.ports.notifier_state import NotifierStateStore
from velkgram.alerting.ports.push_subscriptions import PushSubscriptionStore
from velkgram.channels import ChannelRepository
from velkgram.channels.adapters.postgres.repository import PostgresChannelRepository
from velkgram.channels.adapters.sqlite.repository import SqliteChannelRepository
from velkgram.ingestion import IngestionQueries, MessageRepository
from velkgram.ingestion.adapters.postgres.queries import PostgresIngestionQueries
from velkgram.ingestion.adapters.postgres.repository import PostgresMessageRepository
from velkgram.ingestion.adapters.sqlite.queries import SqliteIngestionQueries
from velkgram.ingestion.adapters.sqlite.repository import SqliteMessageRepository
from velkgram.offers import LinkRepository, OfferQueries, OfferRepository
from velkgram.offers.adapters.postgres.links import PostgresLinkRepository
from velkgram.offers.adapters.postgres.post_images import PostgresPostImageRepository
from velkgram.offers.adapters.postgres.queries import PostgresOfferQueries
from velkgram.offers.adapters.postgres.repository import PostgresOfferRepository
from velkgram.offers.adapters.sqlite.links import SqliteLinkRepository
from velkgram.offers.adapters.sqlite.post_images import SqlitePostImageRepository
from velkgram.offers.adapters.sqlite.queries import SqliteOfferQueries
from velkgram.offers.adapters.sqlite.repository import SqliteOfferRepository
from velkgram.offers.ports.post_images import PostImageRepository
from velkgram.shared.adapters.postgres.signal import PostgresChangeSignal
from velkgram.shared.adapters.postgres.versions import bump_version as pg_bump_version
from velkgram.shared.adapters.signal_polling import PollingChangeSignal
from velkgram.shared.config import Settings
from velkgram.shared.db import (
    Database,
    bump_version,
    connect,
    make_engine,
    pg_transaction,
    transaction,
)
from velkgram.shared.migrate import apply_migrations, upgrade_head
from velkgram.shared.ports import ChangeSignal, Clock
from velkgram.wishlist import WishRepository
from velkgram.wishlist.adapters.postgres.repository import PostgresWishRepository
from velkgram.wishlist.adapters.sqlite.repository import SqliteWishRepository

MIGRATION_PACKAGES = (
    "velkgram.shared",
    "velkgram.accounts",
    "velkgram.channels",
    "velkgram.wishlist",
    "velkgram.ingestion",
    "velkgram.alerting",
    "velkgram.offers",
)


def open_database(settings: Settings) -> Database:
    """The Postgres engine when DATABASE_URL is set, otherwise a SQLite connection."""
    if settings.database_url:
        return make_engine(settings.database_url)
    return connect(settings.db_path)


def close_database(db: Database) -> None:
    """Close a SQLite connection; dispose the Postgres engine's pool."""
    if isinstance(db, Engine):
        db.dispose()
    else:
        db.close()


def migrate(db: Database) -> list[str]:
    """Bring the schema up to date; returns what was applied (SQLite only reports names)."""
    if isinstance(db, Engine):
        upgrade_head(db)
        return []
    return apply_migrations(db, MIGRATION_PACKAGES)


def is_storage_unavailable(exc: Exception) -> bool:
    """The database cannot answer yet: the schema is missing (before the first `migrate`) or the
    server is unreachable (Postgres restarting). Other SQL errors are bugs and are not swallowed.
    """
    if isinstance(exc, sqlite3.OperationalError | OperationalError):
        return True
    return isinstance(exc, ProgrammingError) and isinstance(exc.orig, UndefinedTable)


def user_repo(db: Database) -> UserRepository:
    return PostgresUserRepository(db) if isinstance(db, Engine) else SqliteUserRepository(db)


def channel_repo(db: Database) -> ChannelRepository:
    return PostgresChannelRepository(db) if isinstance(db, Engine) else SqliteChannelRepository(db)


def wish_repo(db: Database) -> WishRepository:
    return PostgresWishRepository(db) if isinstance(db, Engine) else SqliteWishRepository(db)


def message_repo(db: Database, clock: Clock) -> MessageRepository:
    if isinstance(db, Engine):
        return PostgresMessageRepository(db, clock)
    return SqliteMessageRepository(db, clock)


def ingestion_queries(db: Database) -> IngestionQueries:
    if isinstance(db, Engine):
        return PostgresIngestionQueries(db)
    return SqliteIngestionQueries(db)


def alert_repo(db: Database) -> AlertRepository:
    return PostgresAlertRepository(db) if isinstance(db, Engine) else SqliteAlertRepository(db)


def alert_queries(db: Database) -> AlertQueries:
    return PostgresAlertQueries(db) if isinstance(db, Engine) else SqliteAlertQueries(db)


def notifier_state(db: Database) -> NotifierStateStore:
    if isinstance(db, Engine):
        return PostgresNotifierStateStore(db)
    return SqliteNotifierStateStore(db)


def push_subscriptions(db: Database) -> PushSubscriptionStore:
    if isinstance(db, Engine):
        return PostgresPushSubscriptionStore(db)
    return SqlitePushSubscriptionStore(db)


def offer_repo(db: Database) -> OfferRepository:
    return PostgresOfferRepository(db) if isinstance(db, Engine) else SqliteOfferRepository(db)


def offer_queries(db: Database) -> OfferQueries:
    return PostgresOfferQueries(db) if isinstance(db, Engine) else SqliteOfferQueries(db)


def link_repo(db: Database) -> LinkRepository:
    return PostgresLinkRepository(db) if isinstance(db, Engine) else SqliteLinkRepository(db)


def post_image_repo(db: Database) -> PostImageRepository:
    if isinstance(db, Engine):
        return PostgresPostImageRepository(db)
    return SqlitePostImageRepository(db)


def change_signal(db: Database) -> ChangeSignal:
    return PostgresChangeSignal(db) if isinstance(db, Engine) else PollingChangeSignal(db)


def bump_state_version(db: Database, name: str) -> None:
    """Bump a state version in its own transaction (what a web write does to wake the collector)."""
    if isinstance(db, Engine):
        with pg_transaction(db) as conn:
            pg_bump_version(conn, name)
    else:
        with transaction(db):
            bump_version(db, name)
