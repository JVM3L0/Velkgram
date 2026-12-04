"""`/api/v1/users`: administrator-only account management."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.apps.web_support import make_client, make_user_client, sender_of
from velkgram.apps.web.api_support import CSRF_HEADER, CSRF_VALUE

CSRF = {CSRF_HEADER: CSRF_VALUE}


@pytest.fixture
def admin(tmp_path: Path) -> TestClient:
    return make_client(tmp_path)


def _create(admin: TestClient, username: str = "bia", role: str = "user") -> dict:  # type: ignore[type-arg]
    r = admin.post("/api/v1/users", json={"username": username, "role": role}, headers=CSRF)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_the_list_shows_every_user(tmp_path: Path, admin: TestClient) -> None:
    make_user_client(tmp_path, "ana")
    users = admin.get("/api/v1/users").json()
    assert [(u["username"], u["role"], u["enabled"], u["can_login"]) for u in users] == [
        ("admin", "admin", True, True),
        ("ana", "user", True, True),
    ]
    assert users[0]["telegram_chat_id"] is None and users[0]["created_at"]


def test_creating_a_user_returns_the_generated_password_once(
    tmp_path: Path, admin: TestClient
) -> None:
    body = _create(admin)
    assert body["user"]["username"] == "bia" and body["user"]["role"] == "user"
    assert len(body["password"]) >= 12
    assert "password" not in admin.get("/api/v1/users").text
    fresh = make_client(tmp_path, login=False)
    login = fresh.post(
        "/api/v1/auth/login",
        json={"username": "bia", "password": body["password"]},
        headers=CSRF,
    )
    assert login.status_code == 200


def test_an_invalid_or_duplicate_username_names_the_field(admin: TestClient) -> None:
    bad = admin.post("/api/v1/users", json={"username": "a", "role": "user"}, headers=CSRF)
    assert bad.status_code == 400 and "username" in bad.json()["error"]["fields"]
    _create(admin)
    dup = admin.post("/api/v1/users", json={"username": "bia", "role": "user"}, headers=CSRF)
    assert dup.status_code == 400 and dup.json()["error"]["code"] == "invalid_user"
    role = admin.post("/api/v1/users", json={"username": "caio", "role": "root"}, headers=CSRF)
    assert role.status_code == 400 and role.json()["error"]["code"] == "validation"


def test_a_password_reset_returns_a_new_one_that_works(tmp_path: Path, admin: TestClient) -> None:
    created = _create(admin)
    uid = created["user"]["id"]
    reset = admin.post(f"/api/v1/users/{uid}/password-reset", headers=CSRF).json()
    assert reset["password"] != created["password"]
    fresh = make_client(tmp_path, login=False)
    old = fresh.post(
        "/api/v1/auth/login",
        json={"username": "bia", "password": created["password"]},
        headers=CSRF,
    )
    new = fresh.post(
        "/api/v1/auth/login", json={"username": "bia", "password": reset["password"]}, headers=CSRF
    )
    assert old.status_code == 401 and new.status_code == 200


def test_disabling_a_user_ends_their_access_and_the_last_admin_stays(
    tmp_path: Path, admin: TestClient
) -> None:
    ana = make_user_client(tmp_path, "ana")
    uid = next(u["id"] for u in admin.get("/api/v1/users").json() if u["username"] == "ana")
    off = admin.put(f"/api/v1/users/{uid}/enabled", json={"enabled": False}, headers=CSRF)
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert ana.get("/api/v1/me").status_code == 401
    last = admin.put("/api/v1/users/1/enabled", json={"enabled": False}, headers=CSRF)
    assert last.status_code == 400 and last.json()["error"]["code"] == "invalid_user"


def test_the_admin_sets_a_users_telegram_id(admin: TestClient) -> None:
    uid = _create(admin)["user"]["id"]
    r = admin.put(f"/api/v1/users/{uid}/telegram", json={"chat_id": "777"}, headers=CSRF)
    assert r.status_code == 200 and r.json()["telegram_chat_id"] == "777"
    bad = admin.put(f"/api/v1/users/{uid}/telegram", json={"chat_id": "x"}, headers=CSRF)
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_chat_id"


def test_the_broadcast_test_reports_each_user(admin: TestClient) -> None:
    no_ids = admin.post("/api/v1/users/test", headers=CSRF)
    assert no_ids.status_code == 400 and no_ids.json()["error"]["code"] == "no_telegram_ids"
    uid = _create(admin)["user"]["id"]
    admin.put(f"/api/v1/users/{uid}/telegram", json={"chat_id": "777"}, headers=CSRF)
    r = admin.post("/api/v1/users/test", headers=CSRF)
    assert r.status_code == 200
    assert r.json()["results"] == [
        {"username": "admin", "sent": False, "detail": "sem id do Telegram"},
        {"username": "bia", "sent": True, "detail": "enviado"},
    ]
    assert sender_of(admin).chats == [777]


def test_unknown_users_are_a_404(admin: TestClient) -> None:
    for call in (
        admin.post("/api/v1/users/999/password-reset", headers=CSRF),
        admin.put("/api/v1/users/999/enabled", json={"enabled": True}, headers=CSRF),
        admin.put("/api/v1/users/x/telegram", json={"chat_id": "1"}, headers=CSRF),
    ):
        assert call.status_code == 404 and call.json()["error"]["code"] == "not_found"


def test_regular_users_get_a_403_everywhere(tmp_path: Path) -> None:
    make_client(tmp_path)
    ana = make_user_client(tmp_path, "ana")
    calls = [
        ana.get("/api/v1/users"),
        ana.post("/api/v1/users", json={"username": "xyz", "role": "user"}, headers=CSRF),
        ana.post("/api/v1/users/test", headers=CSRF),
        ana.post("/api/v1/users/1/password-reset", headers=CSRF),
        ana.put("/api/v1/users/1/enabled", json={"enabled": False}, headers=CSRF),
        ana.put("/api/v1/users/1/telegram", json={"chat_id": "5"}, headers=CSRF),
    ]
    assert {c.status_code for c in calls} == {403}
    assert {c.json()["error"]["code"] for c in calls} == {"forbidden"}


def test_anonymous_calls_get_a_401(tmp_path: Path) -> None:
    anonymous = make_client(tmp_path, login=False)
    assert anonymous.get("/api/v1/users").status_code == 401
