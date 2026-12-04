from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from tests.apps.web_support import make_client, make_settings
from tests.fakes.clock import FakeClock
from velkgram.shared.db import connect

NOW = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)


def _iso(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _client(tmp_path: Path) -> TestClient:
    return make_client(tmp_path, clock=FakeClock(NOW))


def _channel(tmp_path: Path, *, created_at: datetime, last_message: datetime | None) -> None:
    conn = connect(make_settings(tmp_path).db_path)
    try:
        conn.execute(
            "INSERT INTO channels (id, ref, telegram_id, name, status, enabled, "
            "silent_after_hours, created_at) VALUES (1, '@promos', -1001234567890, 'Promos BR', "
            "'active', 1, 12, ?)",
            (_iso(created_at),),
        )
        if last_message is not None:
            conn.execute(
                "INSERT INTO messages (channel_id, message_id, date, received_at, text, links, "
                "has_photo, source) VALUES (-1001234567890, 1, ?, ?, 't', '[]', 0, 'live')",
                (_iso(last_message), _iso(last_message)),
            )
        conn.commit()
    finally:
        conn.close()


def _heartbeat(
    tmp_path: Path,
    *,
    age_s: int,
    state: str = "connected",
    reason: str | None = None,
    messages: int = 10,
    alerts: int = 2,
) -> None:
    conn = connect(make_settings(tmp_path).db_path)
    try:
        conn.execute(
            "INSERT INTO collector_heartbeat (id, last_seen, connection_state, fatal_reason, "
            "messages_seen, alerts_sent) VALUES (1, ?, ?, ?, ?, ?)",
            (_iso(NOW - timedelta(seconds=age_s)), state, reason, messages, alerts),
        )
        conn.commit()
    finally:
        conn.close()
