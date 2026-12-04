"""`GET /api/v1/system/ingestion`: administrator-only collector status."""

from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from tests.apps.web_support import make_client, make_settings, make_user_client
from tests.fakes.clock import FakeClock
from tests.ingestion.web.test_status_router import NOW, _channel, _heartbeat, _iso
from velkgram.shared.db import connect


def _client(tmp_path: Path) -> TestClient:
    return make_client(tmp_path, clock=FakeClock(NOW))


def test_without_a_heartbeat_the_collector_never_ran(tmp_path: Path) -> None:
    body = _client(tmp_path).get("/api/v1/system/ingestion").json()
    assert body["collector"] is None
    assert body["banner"]["kind"] == "error" and "nunca rodou" in body["banner"]["title"]
    assert body["channels"] == [] and body["failures"] == []
    assert body["enrich"] == {"last_run_at": None, "pending": 0, "blocked": 0}
    assert body["stale_after_seconds"] == 90


def test_a_fresh_heartbeat_is_ok_and_a_stale_one_is_flagged(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _heartbeat(tmp_path, age_s=90, messages=10, alerts=2)
    body = client.get("/api/v1/system/ingestion").json()
    assert body["collector"]["state"] == "connected" and body["collector"]["stale"] is False
    assert (body["collector"]["messages_seen"], body["collector"]["alerts_sent"]) == (10, 2)
    assert body["banner"]["kind"] == "ok"
    conn = connect(make_settings(tmp_path).db_path)
    try:
        conn.execute(
            "UPDATE collector_heartbeat SET last_seen = ?", (_iso(NOW - timedelta(seconds=91)),)
        )
        conn.commit()
    finally:
        conn.close()
    stale = client.get("/api/v1/system/ingestion").json()
    assert stale["collector"]["stale"] is True and stale["banner"]["kind"] == "warning"


def test_a_fatal_heartbeat_carries_the_reason(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _heartbeat(tmp_path, age_s=5, state="fatal", reason="sessão <x>")
    body = client.get("/api/v1/system/ingestion").json()
    assert body["collector"]["state"] == "fatal" and body["collector"]["reason"] == "sessão <x>"
    assert body["banner"]["kind"] == "error"


def test_channels_report_silence(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _channel(tmp_path, created_at=NOW - timedelta(days=3), last_message=NOW - timedelta(hours=13))
    channel = client.get("/api/v1/system/ingestion").json()["channels"][0]
    assert channel["name"] == "Promos BR" and channel["silent"] is True
    assert channel["silent_after_hours"] == 12 and channel["last_message_at"]


def test_the_status_is_for_administrators_only(tmp_path: Path) -> None:
    anonymous = make_client(tmp_path, login=False)
    assert anonymous.get("/api/v1/system/ingestion").status_code == 401
    ana = make_user_client(tmp_path, "ana")
    r = ana.get("/api/v1/system/ingestion")
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
