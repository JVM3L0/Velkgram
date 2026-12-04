"""`/api/v1/channels`: administrator-only channel management."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.apps.web_support import make_client, make_settings, make_user_client
from tests.fakes.clock import FakeClock
from velkgram.apps.web.api_support import CSRF_HEADER, CSRF_VALUE
from velkgram.channels import ChannelCommands
from velkgram.channels.adapters.sqlite.repository import SqliteChannelRepository
from velkgram.shared.db import connect

CSRF = {CSRF_HEADER: CSRF_VALUE}
CLOCK = FakeClock(datetime(2026, 11, 4, 12, 0, tzinfo=UTC))
BIG = 1_001_234_567_890_123_456  # a Telegram id above 2^53


@pytest.fixture
def admin(tmp_path: Path) -> TestClient:
    return make_client(tmp_path, clock=CLOCK)


def _activate(tmp_path: Path, channel_id: int, telegram_id: int, name: str) -> None:
    conn = connect(make_settings(tmp_path).db_path)
    try:
        ChannelCommands(SqliteChannelRepository(conn), CLOCK).activate(
            channel_id, telegram_id, name
        )
    finally:
        conn.close()


def _add(admin: TestClient, ref: str = "https://t.me/Promos_BR") -> dict:  # type: ignore[type-arg]
    r = admin.post("/api/v1/channels", json={"ref": ref}, headers=CSRF)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_adding_a_channel_normalises_the_reference_and_starts_pending(admin: TestClient) -> None:
    channel = _add(admin)
    assert channel["ref"] == "@promos_br" and channel["status"] == "pending"
    assert channel["telegram_id"] is None and channel["enabled"] is True
    assert channel["last_message_at"] is None
    assert [c["ref"] for c in admin.get("/api/v1/channels").json()] == ["@promos_br"]


@pytest.mark.parametrize("ref", ["", "1234", "not a channel!", "@ab"])
def test_an_invalid_reference_names_the_field(admin: TestClient, ref: str) -> None:
    r = admin.post("/api/v1/channels", json={"ref": ref}, headers=CSRF)
    error = r.json()["error"]
    assert r.status_code == 400 and error["code"] == "invalid_channel" and "ref" in error["fields"]


def test_a_duplicate_channel_is_refused(admin: TestClient) -> None:
    _add(admin)
    r = admin.post("/api/v1/channels", json={"ref": "@promos_br"}, headers=CSRF)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_channel"


def test_an_active_channel_shows_its_64_bit_id_as_a_string(
    tmp_path: Path, admin: TestClient
) -> None:
    channel = _add(admin)
    _activate(tmp_path, channel["id"], -BIG, "Promos BR")
    shown = admin.get("/api/v1/channels").json()[0]
    assert shown["telegram_id"] == str(-BIG) and shown["name"] == "Promos BR"
    assert shown["status"] == "active"


def test_enabled_toggles_and_delete_removes(admin: TestClient) -> None:
    cid = _add(admin)["id"]
    off = admin.put(f"/api/v1/channels/{cid}/enabled", json={"enabled": False}, headers=CSRF)
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert admin.delete(f"/api/v1/channels/{cid}", headers=CSRF).status_code == 204
    assert admin.get("/api/v1/channels").json() == []


def test_unknown_channels_are_a_404(admin: TestClient) -> None:
    for call in (
        admin.put("/api/v1/channels/99/enabled", json={"enabled": True}, headers=CSRF),
        admin.delete("/api/v1/channels/99", headers=CSRF),
        admin.delete("/api/v1/channels/x", headers=CSRF),
    ):
        assert call.status_code == 404 and call.json()["error"]["code"] == "not_found"


def test_regular_users_get_a_403_and_anonymous_a_401(tmp_path: Path) -> None:
    anonymous = make_client(tmp_path, login=False)
    assert anonymous.get("/api/v1/channels").status_code == 401
    ana = make_user_client(tmp_path, "ana")
    calls = [
        ana.get("/api/v1/channels"),
        ana.post("/api/v1/channels", json={"ref": "@canal_x"}, headers=CSRF),
        ana.put("/api/v1/channels/1/enabled", json={"enabled": False}, headers=CSRF),
        ana.delete("/api/v1/channels/1", headers=CSRF),
    ]
    assert {c.status_code for c in calls} == {403}
