"""Tables owned by `alerting`."""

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
    Text,
)

metadata = MetaData()

alerts = Table(
    "alerts",
    metadata,
    Column("id", Integer, Identity(always=False), primary_key=True),
    Column("wish_id", Integer, nullable=False),
    Column("channel_id", BigInteger, nullable=False),
    Column("message_id", BigInteger, nullable=False),
    Column("price_cents", BigInteger),
    Column("price_unknown", Boolean, nullable=False),
    Column("dedup_key", Text, nullable=False),  # space-separated keys
    Column("status", Text, nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("delayed_minutes", Integer),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("sent_at", DateTime(timezone=True)),
    Column("latency_telegram_ms", Integer, nullable=False),
    Column("latency_internal_ms", Integer, nullable=False),
    Column("last_error", Text),
    Column("kind", Text, nullable=False, server_default="offer"),
    Column("over_max", Boolean, nullable=False, server_default="false"),
    Column("offer_channel_id", BigInteger),
    Column("offer_message_id", BigInteger),
    Column("payload", Text),
    CheckConstraint(
        "status IN ('pending', 'sent', 'failed', 'expired')", name="alerts_status_check"
    ),
    CheckConstraint("kind IN ('offer', 'coupon')", name="alerts_kind_check"),
)
Index("idx_alerts_created_at", alerts.c.created_at)
Index("idx_alerts_status_created_at", alerts.c.status, alerts.c.created_at)
Index("idx_alerts_message", alerts.c.channel_id, alerts.c.message_id)

alert_suppressions = Table(
    "alert_suppressions",
    metadata,
    Column("id", Integer, Identity(always=False), primary_key=True),
    Column("channel_id", BigInteger, nullable=False),
    Column("message_id", BigInteger, nullable=False),
    Column("wish_id", Integer, nullable=False),
    Column("rule", Text, nullable=False),
    Column("matched_alert_id", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "rule IN ('origin', 'wish_price', 'wish_text', 'wish_coupon')",
        name="alert_suppressions_rule_check",
    ),
)
Index("idx_alert_suppressions_created_at", alert_suppressions.c.created_at)

notifier_state = Table(
    "notifier_state",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("status", Text, nullable=False),
    Column("detail", Text),
    Column("chat_id", BigInteger),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("id = 1", name="notifier_state_id_check"),
    CheckConstraint(
        "status IN ('ok', 'needs_start', 'error', 'disabled')", name="notifier_state_status_check"
    ),
)

# No foreign key to users: that table belongs to accounts. Rows of a removed user are never
# read, because alerts only reach users that still exist.
push_subscriptions = Table(
    "push_subscriptions",
    metadata,
    Column("id", Integer, Identity(always=False), primary_key=True),
    Column("user_id", Integer, nullable=False),
    Column("endpoint", Text, nullable=False, unique=True),
    Column("p256dh", Text, nullable=False),
    Column("auth", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index("idx_push_subscriptions_user", push_subscriptions.c.user_id)
