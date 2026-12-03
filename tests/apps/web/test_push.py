import dataclasses
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.apps.web_support import PASSWORD, make_settings
from tests.fakes.push_sender import FakePushSender
from velkgram.alerting.adapters.sqlite.push_subscriptions import SqlitePushSubscriptionStore
from velkgram.alerting.adapters.vapid_keys import generate_vapid_keys
from velkgram.alerting.domain.push import PushSubscription
from velkgram.alerting.ports.push_sender import PushFailed
from velkgram.apps.storage import MIGRATION_PACKAGES
from velkgram.apps.web.main import create_app
from velkgram.shared.config import Settings
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations

FCM = "https://fcm.googleapis.com/fcm/send/"
KEYS = {
    "p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u",
    "auth": "tBHItJI5svbpez7KI4CCXg",
}
PUBLIC_KEY = generate_vapid_keys()[1]


def _settings(tmp_path: Path, *, push: bool = True) -> Settings:
    base = make_settings(tmp_path)
    if not push:
        return base
    private, public = generate_vapid_keys()
    return dataclasses.replace(
        base,
        vapid_private_key=private,
        vapid_public_key=public,
        vapid_subject="mailto:owner@example.com",
    )


def _client(
    tmp_path: Path,
    *,
    push: bool = True,
    login: str | None = "admin",
    sender: FakePushSender | None = None,
) -> tuple[TestClient, Settings, FakePushSender]:
    settings = _settings(tmp_path, push=push)
    conn = connect(settings.db_path)
    try:
        apply_migrations(conn, MIGRATION_PACKAGES)
    finally:
        conn.close()
    fake = sender or FakePushSender()
    client = TestClient(create_app(settings, push_sender=fake), follow_redirects=False)
    if login == "admin":
        assert (
            client.post("/login", data={"username": "admin", "password": PASSWORD}).status_code
            == 303
        )
    return client, settings, fake


def _ana(settings: Settings, tmp_path: Path, sender: FakePushSender) -> TestClient:
    from velkgram.accounts import Role, UserCommands
    from velkgram.accounts.adapters.sqlite.repository import SqliteUserRepository
    from velkgram.apps.web.auth import hash_password, verify_password
    from velkgram.shared.adapters.clock_system import SystemClock

    conn = connect(settings.db_path)
    try:
        repo = SqliteUserRepository(conn)
        if repo.get_by_username("ana") is None:
            UserCommands(repo, SystemClock(), hash_password, verify_password).create(
                "ana", "senha-forte-1", Role.USER
            )
    finally:
        conn.close()
    client = TestClient(create_app(settings, push_sender=sender), follow_redirects=False)
    assert (
        client.post("/login", data={"username": "ana", "password": "senha-forte-1"}).status_code
        == 303
    )
    return client


def _rows(settings: Settings, user_id: int) -> list[PushSubscription]:
    conn = connect(settings.db_path)
    try:
        return SqlitePushSubscriptionStore(conn).for_user(user_id)
    finally:
        conn.close()


def _subscribe(client: TestClient, name: str = "a", **overrides: object) -> int:
    body: dict[str, object] = {"endpoint": f"{FCM}{name}", "keys": dict(KEYS)}
    body.update(overrides)
    return client.post("/push/subscribe", json=body).status_code


def _seed(settings: Settings, user_id: int, name: str) -> None:
    conn = connect(settings.db_path)
    try:
        SqlitePushSubscriptionStore(conn).add(
            PushSubscription(
                None, user_id, f"{FCM}{name}", KEYS["p256dh"], KEYS["auth"], datetime.now(UTC)
            )
        )
    finally:
        conn.close()


# --- disabled on the server ---------------------------------------------------------------


def test_nothing_push_related_is_exposed_when_push_is_disabled(tmp_path: Path) -> None:
    client, _, _ = _client(tmp_path, push=False)
    assert client.get("/push/key").status_code == 404
    assert _subscribe(client) == 404
    for page in ("/perfil", "/wishes"):
        html = client.get(page).text
        assert "data-push" not in html and "push.js" not in html


# --- authentication -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/push/key"),
        ("post", "/push/subscribe"),
        ("post", "/push/unsubscribe"),
        ("post", "/push/status"),
        ("post", "/push/teste"),
    ],
)
def test_every_push_route_needs_a_login(tmp_path: Path, method: str, path: str) -> None:
    client, _, _ = _client(tmp_path, login=None)
    response = getattr(client, method)(path)
    assert response.status_code == 303 and response.headers["location"] == "/login"


def test_the_public_key_is_served_to_a_logged_in_user(tmp_path: Path) -> None:
    client, settings, _ = _client(tmp_path)
    response = client.get("/push/key")
    assert response.status_code == 200
    assert response.json() == {"key": settings.vapid_public_key}


# --- subscribe ----------------------------------------------------------------------------


def test_subscribe_stores_the_device_for_the_caller(tmp_path: Path) -> None:
    client, settings, _ = _client(tmp_path)
    assert _subscribe(client) == 204
    [row] = _rows(settings, 1)
    assert row.endpoint == f"{FCM}a" and row.p256dh == KEYS["p256dh"] and row.auth == KEYS["auth"]


def test_subscribing_again_does_not_duplicate(tmp_path: Path) -> None:
    client, settings, _ = _client(tmp_path)
    assert _subscribe(client) == 204 and _subscribe(client) == 204
    assert len(_rows(settings, 1)) == 1


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/x",
        "https://evil.example/x",
        "https://169.254.169.254/latest/meta-data",
        "https://fcm.googleapis.com@evil.example/x",
        "https://fcm.googleapis.com.evil.example/x",
        "",
        None,
        42,
    ],
)
def test_a_hostile_endpoint_is_rejected_and_nothing_is_stored(
    tmp_path: Path, endpoint: object
) -> None:
    client, settings, _ = _client(tmp_path)
    assert _subscribe(client, endpoint=endpoint) == 400
    assert _rows(settings, 1) == []


@pytest.mark.parametrize(
    "keys",
    [
        None,
        {},
        {"p256dh": KEYS["p256dh"]},
        {"auth": KEYS["auth"]},
        {"p256dh": "", "auth": KEYS["auth"]},
        {"p256dh": "x" * 500, "auth": KEYS["auth"]},
        {"p256dh": KEYS["p256dh"], "auth": "a" * 200},
        {"p256dh": "not base64 !!", "auth": KEYS["auth"]},
        {"p256dh": 7, "auth": KEYS["auth"]},
        "text",
    ],
)
def test_bad_keys_are_rejected(tmp_path: Path, keys: object) -> None:
    client, settings, _ = _client(tmp_path)
    assert _subscribe(client, keys=keys) == 400
    assert _rows(settings, 1) == []


@pytest.mark.parametrize("raw", [b"not json", b"[]", b'"text"', b"null", b"x" * 20000])
def test_a_body_that_is_not_a_small_json_object_is_rejected(tmp_path: Path, raw: bytes) -> None:
    client, settings, _ = _client(tmp_path)
    response = client.post(
        "/push/subscribe", content=raw, headers={"content-type": "application/json"}
    )
    assert response.status_code == 400 and _rows(settings, 1) == []


# --- unsubscribe, status and ownership ------------------------------------------------------


def test_unsubscribe_removes_only_the_callers_own_device(tmp_path: Path) -> None:
    admin, settings, sender = _client(tmp_path)
    ana = _ana(settings, tmp_path, sender)
    assert _subscribe(ana, "ana-phone") == 204
    # The admin cannot remove Ana's device by knowing (or guessing) the endpoint.
    assert admin.post("/push/unsubscribe", json={"endpoint": f"{FCM}ana-phone"}).status_code == 204
    assert len(_rows(settings, 2)) == 1
    assert ana.post("/push/unsubscribe", json={"endpoint": f"{FCM}ana-phone"}).status_code == 204
    assert _rows(settings, 2) == []


def test_status_tells_whether_this_device_belongs_to_the_caller(tmp_path: Path) -> None:
    admin, settings, sender = _client(tmp_path)
    ana = _ana(settings, tmp_path, sender)
    _subscribe(ana, "ana-phone")
    assert ana.post("/push/status", json={"endpoint": f"{FCM}ana-phone"}).json() == {
        "subscribed": True
    }
    assert admin.post("/push/status", json={"endpoint": f"{FCM}ana-phone"}).json() == {
        "subscribed": False
    }
    assert admin.post("/push/status", json={"endpoint": f"{FCM}unknown"}).json() == {
        "subscribed": False
    }


def test_a_device_moves_to_whoever_subscribes_it_last(tmp_path: Path) -> None:
    admin, settings, sender = _client(tmp_path)
    ana = _ana(settings, tmp_path, sender)
    _subscribe(admin, "shared")
    _subscribe(ana, "shared")
    assert _rows(settings, 1) == [] and len(_rows(settings, 2)) == 1


def test_unsubscribe_and_status_reject_a_missing_endpoint(tmp_path: Path) -> None:
    client, _, _ = _client(tmp_path)
    assert client.post("/push/unsubscribe", json={}).status_code == 400
    assert client.post("/push/status", json={"endpoint": 5}).status_code == 400


# --- test push ----------------------------------------------------------------------------


def test_the_test_push_without_a_device_says_so_in_portuguese(tmp_path: Path) -> None:
    client, _, sender = _client(tmp_path)
    response = client.post("/push/teste")
    assert response.status_code == 409
    assert "Nenhum aparelho" in response.json()["message"] and sender.sent == []


def test_the_test_push_reaches_the_callers_devices(tmp_path: Path) -> None:
    client, settings, sender = _client(tmp_path)
    _seed(settings, 1, "mine")
    _seed(settings, 2, "someone-else")
    response = client.post("/push/teste")
    assert response.status_code == 200 and "enviada" in response.json()["message"]
    assert [e for e, _ in sender.sent] == [f"{FCM}mine"]
    assert json.loads(sender.sent[0][1])["url"] == "/alerts"


def test_a_failing_test_push_is_reported_without_leaking_the_endpoint(tmp_path: Path) -> None:
    failing = FakePushSender({f"{FCM}mine": PushFailed("status_500")})
    client, settings, _ = _client(tmp_path, sender=failing)
    _seed(settings, 1, "mine")
    response = client.post("/push/teste")
    assert response.status_code == 502
    assert "mine" not in response.text and FCM not in response.text


# --- service worker, banner and profile ----------------------------------------------------


@pytest.mark.parametrize("push", [True, False])
def test_the_service_worker_is_public_and_scoped_to_the_whole_site(
    tmp_path: Path, push: bool
) -> None:
    client, _, _ = _client(tmp_path, push=push, login=None)
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["service-worker-allowed"] == "/"
    assert "addEventListener" in response.text


def test_the_banner_and_the_profile_controls_render_for_a_logged_in_user(tmp_path: Path) -> None:
    client, _, _ = _client(tmp_path)
    wishes = client.get("/wishes").text
    assert "data-push-banner" in wishes and "push.js" in wishes
    assert "Receba os alertas como notificação neste aparelho" in wishes
    assert "Agora não" in wishes and "data-push-enable" in wishes
    profile = client.get("/perfil").text
    assert "data-push-toggle" in profile and "data-push-test" in profile


def test_the_banner_starts_hidden_so_it_never_flashes(tmp_path: Path) -> None:
    html = _client(tmp_path)[0].get("/wishes").text
    start = html.index("data-push-banner")
    assert "hidden" in html[start - 80 : start + 80]


def test_the_login_page_has_no_push_ui(tmp_path: Path) -> None:
    client, _, _ = _client(tmp_path, login=None)
    html = client.get("/login").text
    assert "data-push" not in html and "push.js" not in html


def test_no_get_route_writes(tmp_path: Path) -> None:
    client, settings, _ = _client(tmp_path)
    _seed(settings, 1, "mine")
    before = _rows(settings, 1)
    for path in ("/push/key", "/perfil", "/wishes", "/sw.js"):
        client.get(path)
    assert _rows(settings, 1) == before


def test_the_script_tag_names_the_user_so_the_heal_flag_is_per_login(tmp_path: Path) -> None:
    client, _, _ = _client(tmp_path)
    html = client.get("/wishes").text
    assert 'src="/static/push.js' in html and 'data-user="1"' in html


def test_the_banner_has_a_place_for_messages(tmp_path: Path) -> None:
    html = _client(tmp_path)[0].get("/wishes").text
    # /wishes has no profile controls, so any message slot belongs to the banner
    assert html.index("data-push-message") > html.index("data-push-banner")


def test_a_chunked_body_over_the_cap_is_refused_while_reading(tmp_path: Path) -> None:
    client, settings, _ = _client(tmp_path)

    def chunks() -> Iterator[bytes]:
        for _ in range(64):  # 64 KiB in 1 KiB pieces, no Content-Length
            yield b" " * 1024

    response = client.post(
        "/push/subscribe", content=chunks(), headers={"content-type": "application/json"}
    )
    assert response.status_code == 400 and _rows(settings, 1) == []


def test_a_declared_length_over_the_cap_is_refused_without_reading(tmp_path: Path) -> None:
    from velkgram.alerting.web import push_router

    seen: list[int] = []
    original = push_router.Request.stream

    async def counting(self):  # type: ignore[no-untyped-def]
        async for chunk in original(self):
            seen.append(len(chunk))
            yield chunk

    client, _, _ = _client(tmp_path)
    push_router.Request.stream = counting  # type: ignore[method-assign]
    try:
        response = client.post(
            "/push/subscribe",
            content=b"x" * 20000,
            headers={"content-type": "application/json"},
        )
    finally:
        push_router.Request.stream = original  # type: ignore[method-assign]
    assert response.status_code == 400 and seen == []


def test_the_profile_buttons_wrap_and_hidden_really_hides_them(tmp_path: Path) -> None:
    # Beer CSS sets `display` on buttons, which beats the browser's [hidden] rule: without
    # these two rules the test button shows on a device that has no notifications.
    client, _, _ = _client(tmp_path)
    assert 'class="row push-actions"' in client.get("/perfil").text
    css = client.get("/static/velkgram.css").text
    assert ".push-actions" in css and "flex-wrap: wrap" in css.split(".push-actions")[1][:200]
    assert (
        ".push-actions [hidden]" in css
        and "display: none !important" in css.split(".push-actions [hidden]")[1][:80]
    )
