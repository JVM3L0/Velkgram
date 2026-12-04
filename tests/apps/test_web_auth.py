from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.apps.web_support import PASSWORD, login, make_client, make_settings
from tests.fakes.clock import FakeClock
from velkgram.apps.web.main import create_app
from velkgram.shared.config import Settings


def test_create_app_fails_fast_without_the_secret_key(tmp_path: Path) -> None:
    base = make_settings(tmp_path)
    with pytest.raises(ValueError, match="WEB_SECRET_KEY"):
        create_app(Settings(db_path=base.db_path, web_password_hash=base.web_password_hash))


def test_openapi_and_docs_are_disabled(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_the_health_check_answers_without_a_session(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def _clock() -> FakeClock:
    return FakeClock(datetime(2026, 11, 4, tzinfo=UTC))


def _bad(client) -> int:  # type: ignore[no-untyped-def]
    return login(client, "admin", "bad").status_code


def test_login_throttled_after_five_failures(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False, clock=_clock())
    for _ in range(5):
        assert _bad(client) == 401
    response = login(client, "admin", PASSWORD)
    assert response.status_code == 429 and response.json()["error"]["code"] == "rate_limited"


def test_throttle_expires_after_five_minutes(tmp_path: Path) -> None:
    clock = _clock()
    client = make_client(tmp_path, login=False, clock=clock)
    for _ in range(5):
        _bad(client)
    clock.advance(4 * 60)
    assert login(client, "admin", PASSWORD).status_code == 429
    clock.advance(61)
    assert login(client, "admin", PASSWORD).status_code == 200


def test_successful_login_resets_failures(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False, clock=_clock())
    for _ in range(4):
        _bad(client)
    assert login(client, "admin", PASSWORD).status_code == 200
    for _ in range(4):
        assert _bad(client) == 401


def test_failures_outside_window_are_forgotten(tmp_path: Path) -> None:
    clock = _clock()
    client = make_client(tmp_path, login=False, clock=clock)
    for _ in range(4):
        _bad(client)
    clock.advance(16 * 60)
    assert _bad(client) == 401
    assert login(client, "admin", PASSWORD).status_code == 200
