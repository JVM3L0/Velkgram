"""`PUT /api/v1/me/telegram|password|theme` and `POST /api/v1/me/telegram/test`."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from tests.apps.web_support import make_client, make_settings, make_user_client, sender_of
from velkgram.apps.web.api_support import CSRF_HEADER, CSRF_VALUE
from velkgram.shared.db import connect

CSRF = {CSRF_HEADER: CSRF_VALUE}


def _chat(tmp_path: Path, username: str) -> int | None:
    conn = connect(make_settings(tmp_path).db_path)
    try:
        row = conn.execute(
            "SELECT telegram_chat_id FROM users WHERE username = ?", (username,)
        ).fetchone()
    finally:
        conn.close()
    return None if row is None else row[0]


@pytest.fixture
def ana(tmp_path: Path) -> TestClient:
    make_client(tmp_path)
    return make_user_client(tmp_path, "ana")


def _put(client: TestClient, path: str, body: object) -> Response:
    return client.put(f"/api/v1/me/{path}", json=body, headers=CSRF)


def test_saving_a_telegram_id_stores_it_and_null_clears_it(tmp_path: Path, ana: TestClient) -> None:
    saved = _put(ana, "telegram", {"chat_id": " 987654 "})
    assert saved.status_code == 200
    assert saved.json()["telegram_chat_id"] == "987654"
    assert _chat(tmp_path, "ana") == 987654
    assert ana.get("/api/v1/me").json()["user"]["telegram_configured"] is True
    cleared = _put(ana, "telegram", {"chat_id": None})
    assert cleared.json()["telegram_chat_id"] is None
    assert _chat(tmp_path, "ana") is None


def test_a_64_bit_chat_id_stays_a_string(tmp_path: Path, ana: TestClient) -> None:
    big = str(2**63 - 1)
    assert _put(ana, "telegram", {"chat_id": big}).json()["telegram_chat_id"] == big


@pytest.mark.parametrize("raw", ["abc", "-5", "0", "12.5", "9" * 25])
def test_an_invalid_telegram_id_is_rejected(tmp_path: Path, ana: TestClient, raw: str) -> None:
    r = _put(ana, "telegram", {"chat_id": raw})
    assert r.status_code == 400
    error = r.json()["error"]
    assert error["code"] == "invalid_chat_id" and "chat_id" in error["fields"]
    assert _chat(tmp_path, "ana") is None


def test_changing_the_password_needs_the_current_one(ana: TestClient) -> None:
    wrong = _put(ana, "password", {"current": "errada-123", "new": "nova-senha-1"})
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "wrong_password"
    assert ana.get("/api/v1/me").status_code == 200  # a wrong password does not end the session


def test_a_new_password_replaces_the_old_one(tmp_path: Path, ana: TestClient) -> None:
    assert (
        _put(ana, "password", {"current": "senha-forte-1", "new": "nova-senha-1"}).status_code
        == 204
    )
    fresh = TestClient(ana.app)
    old = fresh.post(
        "/api/v1/auth/login", json={"username": "ana", "password": "senha-forte-1"}, headers=CSRF
    )
    new = fresh.post(
        "/api/v1/auth/login", json={"username": "ana", "password": "nova-senha-1"}, headers=CSRF
    )
    assert old.status_code == 401 and new.status_code == 200


def test_a_weak_new_password_is_refused_with_its_field(ana: TestClient) -> None:
    r = _put(ana, "password", {"current": "senha-forte-1", "new": "curta"})
    assert r.status_code == 400
    error = r.json()["error"]
    assert error["code"] == "invalid_password" and "new" in error["fields"]


def test_the_test_alert_goes_to_the_saved_chat(ana: TestClient) -> None:
    _put(ana, "telegram", {"chat_id": "555"})
    r = ana.post("/api/v1/me/telegram/test", headers=CSRF)
    assert r.status_code == 200 and r.json() == {"sent": True}
    assert sender_of(ana).chats == [555]


def test_the_test_alert_needs_a_saved_chat(ana: TestClient) -> None:
    r = ana.post("/api/v1/me/telegram/test", headers=CSRF)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_chat_id"
    assert sender_of(ana).chats == []


def test_a_failed_test_alert_is_a_502_with_the_reason(ana: TestClient) -> None:
    _put(ana, "telegram", {"chat_id": "555"})
    sender_of(ana).result = "needs_start"
    r = ana.post("/api/v1/me/telegram/test", headers=CSRF)
    assert r.status_code == 502 and r.json()["error"]["code"] == "telegram_failed"
    assert "Iniciar" in r.json()["error"]["message"]


def test_the_theme_is_saved_in_the_cookie_the_pages_read(ana: TestClient) -> None:
    r = _put(ana, "theme", {"mode": "dark"})
    assert r.status_code == 204
    assert ana.cookies.get("theme") == "dark"
    assert ana.get("/api/v1/me").json()["theme"] == "dark"
    assert _put(ana, "theme", {"mode": "mocha"}).status_code == 400


def test_every_write_needs_a_session_and_the_header(tmp_path: Path) -> None:
    anonymous = make_client(tmp_path, login=False)
    for method, path, body in (
        ("PUT", "/api/v1/me/telegram", {"chat_id": "1"}),
        ("PUT", "/api/v1/me/password", {"current": "a", "new": "b"}),
        ("PUT", "/api/v1/me/theme", {"mode": "dark"}),
        ("POST", "/api/v1/me/telegram/test", None),
    ):
        no_header = anonymous.request(method, path, json=body)
        assert no_header.status_code == 403, path
        no_session = anonymous.request(method, path, json=body, headers=CSRF)
        assert no_session.status_code == 401, path


def test_changing_the_password_ends_the_other_sessions_but_not_this_one(
    tmp_path: Path, ana: TestClient
) -> None:
    elsewhere = make_user_client(tmp_path, "ana")
    assert elsewhere.get("/api/v1/me").status_code == 200
    changed = _put(ana, "password", {"current": "senha-forte-1", "new": "outra-senha-forte-2"})
    assert changed.status_code == 204
    assert ana.get("/api/v1/me").status_code == 200
    stale = elsewhere.get("/api/v1/me")
    assert stale.status_code == 401 and stale.json()["error"]["code"] == "unauthenticated"


def test_an_admin_password_reset_ends_that_users_sessions(tmp_path: Path) -> None:
    admin = make_client(tmp_path)
    ana = make_user_client(tmp_path, "ana")
    user_id = ana.get("/api/v1/me").json()["user"]["id"]
    reset = admin.post(f"/api/v1/users/{user_id}/password-reset", headers=CSRF)
    assert reset.status_code == 200
    assert ana.get("/api/v1/me").status_code == 401
