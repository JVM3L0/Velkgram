from datetime import UTC, datetime
from pathlib import Path

from tests.apps.web_support import make_settings
from velkgram.shared.db import connect

CHANNEL = -1001234567890
NOW = datetime(2026, 11, 4, 12, 0, tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _seed(tmp_path: Path) -> None:
    conn = connect(make_settings(tmp_path).db_path)
    try:
        for wish_id, name, owner in ((1, "AdminWish", 1), (2, "AnaWish", 2)):
            conn.execute(
                "INSERT INTO wishes (id, name, required_terms, excluded_terms, max_price_cents, "
                "enabled, created_at, updated_at, user_id) "
                "VALUES (?, ?, '[]', '[]', 1000, 1, ?, ?, ?)",
                (wish_id, name, NOW, NOW, owner),
            )
        for wish_id, message_id, status, error in (
            (1, 10, "sent", None),
            (2, 20, "failed", "no_chat"),
            (2, 21, "failed", "timeout after 10s"),
        ):
            conn.execute(
                "INSERT INTO alerts (wish_id, channel_id, message_id, price_cents, price_unknown, "
                "dedup_key, status, attempts, created_at, latency_telegram_ms, "
                "latency_internal_ms, last_error) VALUES (?, ?, ?, 100, 0, ?, ?, 1, ?, 1, 1, ?)",
                (wish_id, CHANNEL, message_id, f"k{message_id}", status, NOW, error),
            )
        conn.commit()
    finally:
        conn.close()
