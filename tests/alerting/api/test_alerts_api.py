"""`GET /api/v1/alerts`: the signed-in user's alert history."""

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.alerting.web.test_alert_router import CHANNEL, NOW, _client, _iso, _seed
from tests.alerting.web.test_alert_router_users import _seed as seed_two_users
from tests.apps.web_support import make_client, make_settings, make_user_client
from velkgram.shared.db import connect


def test_the_alerts_list_has_names_prices_and_links(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _seed(tmp_path, [(1, None, "sent"), (2, 12345, "failed")])
    body = client.get("/api/v1/alerts").json()
    assert [a["message_id"] for a in body["items"]] == ["2", "1"]
    failed, unknown = body["items"]
    assert failed["status"] == "failed" and failed["price_cents"] == 12345
    assert failed["wish"] == "Tênis <b>" and failed["channel"] == "Promos BR"
    assert failed["channel_id"] == str(CHANNEL) and failed["kind"] == "offer"
    assert failed["telegram_url"] == "https://t.me/c/1234567890/2"
    assert (failed["latency_telegram_ms"], failed["latency_internal_ms"]) == (120, 80)
    assert unknown["price_cents"] is None
    assert body["next_cursor"] is None


def test_alerts_paginate_with_an_opaque_cursor(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _seed(tmp_path, [(i, 1000 + i, "sent") for i in range(1, 8)])
    first = client.get("/api/v1/alerts", params={"limit": 3}).json()
    assert [a["message_id"] for a in first["items"]] == ["7", "6", "5"] and first["next_cursor"]
    second = client.get(
        "/api/v1/alerts", params={"limit": 3, "cursor": first["next_cursor"]}
    ).json()
    assert [a["message_id"] for a in second["items"]] == ["4", "3", "2"]
    last = client.get("/api/v1/alerts", params={"limit": 3, "cursor": second["next_cursor"]}).json()
    assert [a["message_id"] for a in last["items"]] == ["1"] and last["next_cursor"] is None


def test_a_new_alert_between_pages_does_not_repeat_or_skip_rows(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _seed(tmp_path, [(i, 1000 + i, "sent") for i in range(1, 8)])
    first = client.get("/api/v1/alerts", params={"limit": 3}).json()
    conn = connect(make_settings(tmp_path).db_path)
    try:
        conn.execute(
            "INSERT INTO alerts (wish_id, channel_id, message_id, price_cents, price_unknown, "
            "dedup_key, status, attempts, created_at, latency_telegram_ms, latency_internal_ms) "
            "VALUES (1, ?, 99, 5, 0, 'k99', 'sent', 1, ?, 1, 1)",
            (CHANNEL, _iso(NOW)),
        )
        conn.commit()
    finally:
        conn.close()
    second = client.get(
        "/api/v1/alerts", params={"limit": 3, "cursor": first["next_cursor"]}
    ).json()
    assert [a["message_id"] for a in second["items"]] == ["4", "3", "2"]  # no repeat of 5


def test_a_malformed_cursor_or_page_size_is_a_validation_error(tmp_path: Path) -> None:
    client = _client(tmp_path)
    stamp = base64.urlsafe_b64encode(b"0001-01-01T00:00:00+14:00|1").decode().rstrip("=")
    for params in (
        {"cursor": "junk"},
        {"cursor": "bm9wZQ"},
        {"cursor": stamp},
        {"limit": 0},
        {"limit": 101},
    ):
        r = client.get("/api/v1/alerts", params=params)
        assert r.status_code == 400 and r.json()["error"]["code"] == "validation", params


@pytest.fixture
def two_users(tmp_path: Path) -> tuple[TestClient, TestClient]:
    admin = make_client(tmp_path)
    ana = make_user_client(tmp_path, "ana")
    seed_two_users(tmp_path)
    return admin, ana


def test_each_user_sees_only_the_alerts_of_their_own_wishes(
    two_users: tuple[TestClient, TestClient],
) -> None:
    admin, ana = two_users
    assert {a["wish"] for a in admin.get("/api/v1/alerts").json()["items"]} == {"AdminWish"}
    assert {a["wish"] for a in ana.get("/api/v1/alerts").json()["items"]} == {"AnaWish"}


def test_a_known_error_gets_its_note_and_an_unknown_one_none(
    two_users: tuple[TestClient, TestClient],
) -> None:
    _, ana = two_users
    notes = {a["message_id"]: a["error_note"] for a in ana.get("/api/v1/alerts").json()["items"]}
    assert "Telegram não configurado" in (notes["20"] or "") and notes["21"] is None


def test_the_alerts_need_a_session(tmp_path: Path) -> None:
    assert make_client(tmp_path, login=False).get("/api/v1/alerts").status_code == 401
