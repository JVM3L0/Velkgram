"""`/api/v1/auth/*` and `/api/v1/me`."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.apps.web_support import PASSWORD, make_client, make_user_client
from velkgram.apps.web.api_support import CSRF_HEADER, CSRF_VALUE

CSRF = {CSRF_HEADER: CSRF_VALUE}


def _login(client: TestClient, username: str = "admin", password: str = PASSWORD):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}, headers=CSRF
    )


def test_login_sets_the_session_and_returns_the_user(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    r = _login(client)
    assert r.status_code == 200
    assert r.json() == {
        "id": 1,
        "username": "admin",
        "role": "admin",
        "telegram_configured": False,
        "telegram_chat_id": None,
    }
    assert client.get("/api/v1/me").status_code == 200


def test_login_with_a_wrong_password_is_a_json_401(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    r = _login(client, password="wrong")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_credentials"
    assert client.get("/api/v1/me").status_code == 401


def test_login_without_the_csrf_header_is_refused(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf"


def test_too_many_failures_lock_the_account_with_a_429(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    for _ in range(5):
        assert _login(client, password="nope").status_code == 401
    r = _login(client, password=PASSWORD)
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"


def test_an_invalid_body_is_a_validation_error(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    r = client.post("/api/v1/auth/login", json={"username": "admin"}, headers=CSRF)
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation"
    assert "password" in r.json()["error"]["fields"]


def test_the_session_from_the_page_login_works_on_the_api(tmp_path: Path) -> None:
    client = make_client(tmp_path)  # logged in through POST /login
    assert client.get("/api/v1/me").json()["user"]["username"] == "admin"


def test_logout_ends_the_session(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    assert client.post("/api/v1/auth/logout", headers=CSRF).status_code == 204
    assert client.get("/api/v1/me").status_code == 401


def test_me_reports_the_user_theme_and_push_availability(tmp_path: Path) -> None:
    client = make_user_client(tmp_path, "maria")
    client.cookies.set("theme", "dark")
    body = client.get("/api/v1/me").json()
    assert body["user"]["username"] == "maria" and body["user"]["role"] == "user"
    assert body["theme"] == "dark"
    assert body["push_available"] is False


def test_a_retired_theme_reads_as_its_nearest_and_an_unknown_one_as_system(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    client.cookies.set("theme", "mocha")
    assert client.get("/api/v1/me").json()["theme"] == "dark"
    client.cookies.set("theme", "neon")
    assert client.get("/api/v1/me").json()["theme"] == "system"


def test_me_without_a_session_is_a_json_401(tmp_path: Path) -> None:
    r = make_client(tmp_path, login=False).get("/api/v1/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"


def test_the_schema_is_served_to_logged_in_users_only(tmp_path: Path) -> None:
    anonymous = make_client(tmp_path, login=False)
    assert anonymous.get("/api/v1/openapi.json").status_code == 401
    logged = make_client(tmp_path)
    schema = logged.get("/api/v1/openapi.json").json()
    assert "/api/v1/me" in schema["paths"]


def test_the_docs_are_off_by_default(tmp_path: Path) -> None:
    assert make_client(tmp_path).get("/api/v1/docs").status_code == 404


def test_the_docs_are_served_when_enabled(tmp_path: Path) -> None:
    from dataclasses import replace

    from tests.apps.web_support import api_login, make_settings
    from velkgram.apps.web.main import create_app

    make_client(tmp_path, login=False)  # migrates the database
    client = TestClient(create_app(replace(make_settings(tmp_path), web_api_docs=True)))
    api_login(client, "admin", PASSWORD)
    r = client.get("/api/v1/docs")
    assert r.status_code == 200 and "swagger" in r.text.lower()
