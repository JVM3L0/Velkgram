"""What `migrate-data` copies: tables in dependency order, with the conversions each needs."""

from dataclasses import dataclass, field

from sqlalchemy import Table

from velkgram.accounts.adapters.postgres.tables import users
from velkgram.alerting.adapters.postgres.tables import (
    alert_suppressions,
    alerts,
    notifier_state,
    push_subscriptions,
)
from velkgram.channels.adapters.postgres.tables import channels
from velkgram.ingestion.adapters.postgres.tables import (
    collector_heartbeat,
    ingestion_cursors,
    message_versions,
    messages,
)
from velkgram.offers.adapters.postgres.tables import (
    link_enrich_state,
    offer_codes,
    offer_matches,
    offers,
    post_images,
    product_links,
    retro_runs,
)
from velkgram.shared.adapters.postgres.tables import state_versions
from velkgram.wishlist.adapters.postgres.tables import wishes


@dataclass(frozen=True)
class TableCopy:
    table: Table
    order_by: str
    # column name -> converter name ("ts", "flag", "coupons", "link"); others copy as they are
    convert: dict[str, str] = field(default_factory=dict)
    check: tuple[str, ...] = ()  # columns in the checksum (the key plus the values at risk)
    identity: bool = False  # has an `id` identity column whose sequence must be reset
    skip_id: bool = False  # SQLite has no id column: let Postgres number the rows


def _ts(c: str) -> dict[str, str]:
    return dict.fromkeys(c.split(), "ts")


def _flags(c: str) -> dict[str, str]:
    return dict.fromkeys(c.split(), "flag")


# Parents first; the order is also the order of the report. `schema_migrations` is not copied.
PLAN: tuple[TableCopy, ...] = (
    TableCopy(
        users,
        "id",
        {**_ts("created_at"), **_flags("enabled")},
        ("id", "username", "role", "telegram_chat_id", "enabled", "created_at"),
        identity=True,
    ),
    TableCopy(state_versions, "name", {}, ("name", "version")),
    TableCopy(
        channels,
        "id",
        {**_ts("created_at"), **_flags("enabled")},
        ("id", "ref", "telegram_id", "enabled", "created_at"),
        identity=True,
    ),
    TableCopy(
        wishes,
        "id",
        {**_ts("created_at updated_at"), **_flags("enabled")},
        ("id", "name", "max_price_cents", "enabled", "user_id", "created_at"),
        identity=True,
    ),
    TableCopy(
        messages,
        "channel_id, message_id",
        {**_ts("date received_at deleted_at processed_at"), **_flags("has_photo")},
        ("channel_id", "message_id", "date", "has_photo", "deleted_at", "processed_at"),
    ),
    TableCopy(
        message_versions,
        "channel_id, message_id, version",
        {**_ts("edited_at"), **_flags("sold_out_hint")},
        ("channel_id", "message_id", "version", "edited_at", "sold_out_hint"),
    ),
    TableCopy(
        ingestion_cursors,
        "channel_id",
        _ts("updated_at"),
        ("channel_id", "last_message_id", "updated_at"),
    ),
    TableCopy(
        collector_heartbeat,
        "id",
        _ts("last_seen"),
        ("id", "last_seen", "connection_state", "messages_seen", "alerts_sent"),
    ),
    TableCopy(
        alerts,
        "id",
        {**_ts("created_at sent_at"), **_flags("price_unknown over_max")},
        ("id", "wish_id", "channel_id", "message_id", "price_cents", "status", "created_at"),
        identity=True,
    ),
    TableCopy(
        alert_suppressions,
        "rowid",
        _ts("created_at"),
        ("channel_id", "message_id", "wish_id", "rule", "matched_alert_id", "created_at"),
        skip_id=True,
        identity=True,
    ),
    TableCopy(notifier_state, "id", _ts("updated_at"), ("id", "status", "chat_id", "updated_at")),
    TableCopy(
        push_subscriptions,
        "id",
        _ts("created_at"),
        ("id", "user_id", "endpoint", "created_at"),
        identity=True,
    ),
    TableCopy(
        offers,
        "id",
        {
            **_ts("posted_at updated_at"),
            **_flags("has_photo sold_out deleted comparable"),
            "coupons": "coupons",
            "main_link": "link",
        },
        (
            "id",
            "channel_id",
            "message_id",
            "posted_at",
            "price_cents",
            "store",
            "main_link",
            "sold_out",
            "deleted",
            "comparable",
            "kind",
        ),
        identity=True,
    ),
    TableCopy(
        offer_matches,
        "wish_id, channel_id, message_id",
        _ts("posted_at matched_at"),
        ("wish_id", "channel_id", "message_id", "price_cents", "posted_at"),
    ),
    TableCopy(
        retro_runs,
        "wish_id",
        _ts("started_at finished_at"),
        ("wish_id", "fingerprint", "status", "started_at"),
    ),
    TableCopy(
        product_links,
        "id",
        _ts("next_try_at fetched_at created_at offer_posted_at"),
        ("id", "url", "store", "product_id", "status", "page_price_cents"),
        identity=True,
    ),
    TableCopy(
        link_enrich_state, "id", _ts("last_run_at"), ("id", "pending", "done", "failed", "blocked")
    ),
    TableCopy(
        post_images,
        "channel_id, message_id",
        _ts("fetched_at"),
        ("channel_id", "message_id", "url"),
    ),
    TableCopy(
        offer_codes, "channel_id, message_id, code", {}, ("channel_id", "message_id", "code")
    ),
)

SEED_ONLY = {"users", "state_versions"}
