"""`/api/v1/push/*`: the JSON twin of the page push router."""

import json
from pathlib import Path

import pytest

from tests.alerting.api.support_push import FCM, KEYS, _ana, _client, _rows, _seed
from tests.fakes.push_sender import FakePushSender
from velkgram.alerting.ports.push_sender import PushFailed
from velkgram.apps.web.api_support import CSRF_HEADER, CSRF_VALUE

CSRF = {CSRF_HEADER: CSRF_VALUE}
SUBSCRIBE = "/api/v1/push/subscribe"


def _body(name: str = "a", **over: object) -> dict[str, object]:
    return {"endpoint": f"{FCM}{name}", "keys": dict(KEYS), **over}


def test_nothing_is_exposed_when_push_is_disabled(tmp_path: Path) -> None:
    client, _, _ = _client(tmp_path, push=False)
    assert client.get("/api/v1/push/key").status_code == 404
    assert client.post(SUBSCRIBE, json=_body(), headers=CSRF).status_code == 404
    assert client.get("/api/v1/me").json()["push_available"] is False


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/push/key"),
        ("post", SUBSCRIBE),
        ("post", "/api/v1/push/unsubscribe"),
        ("post", "/api/v1/push/status"),
        ("post", "/api/v1/push/test"),
    ],
)
def test_every_route_needs_a_session_and_the_header(tmp_path: Path, method: str, path: str) -> None:
    client, _, _ = _client(tmp_path, login=None)
    r = getattr(client, method)(path, headers=CSRF)
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"
    if method == "post":
        assert client.post(path).status_code == 403


def test_the_public_key_is_served_and_push_is_available(tmp_path: Path) -> None:
    client, settings, _ = _client(tmp_path)
    assert client.get("/api/v1/push/key").json() == {"key": settings.vapid_public_key}
    assert client.get("/api/v1/me").json()["push_available"] is True


def test_subscribe_stores_the_device_for_the_caller_and_is_idempotent(tmp_path: Path) -> None:
    client, settings, _ = _client(tmp_path)
    assert client.post(SUBSCRIBE, json=_body(), headers=CSRF).status_code == 204
    assert client.post(SUBSCRIBE, json=_body(), headers=CSRF).status_code == 204
    [row] = _rows(settings, 1)
    assert row.endpoint == f"{FCM}a" and row.p256dh == KEYS["p256dh"] and row.auth == KEYS["auth"]


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/x",
        "https://evil.example/x",
        "https://169.254.169.254/latest/meta-data",
        "https://fcm.googleapis.com@evil.example/x",
        "",
    ],
)
def test_a_hostile_endpoint_is_rejected_and_nothing_is_stored(
    tmp_path: Path, endpoint: str
) -> None:
    client, settings, _ = _client(tmp_path)
    r = client.post(SUBSCRIBE, json=_body(endpoint=endpoint), headers=CSRF)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_subscription"
    assert _rows(settings, 1) == []


@pytest.mark.parametrize(
    "keys",
    [
        {"p256dh": "", "auth": KEYS["auth"]},
        {"p256dh": "not base64 !!", "auth": KEYS["auth"]},
        {"p256dh": KEYS["p256dh"], "auth": "a" * 200},
        {"p256dh": KEYS["p256dh"]},
        "text",
    ],
)
def test_bad_keys_are_rejected(tmp_path: Path, keys: object) -> None:
    client, settings, _ = _client(tmp_path)
    r = client.post(SUBSCRIBE, json=_body(keys=keys), headers=CSRF)
    assert r.status_code == 400 and r.json()["error"]["code"] in {
        "invalid_subscription",
        "validation",
    }
    assert _rows(settings, 1) == []


def test_an_oversized_body_is_refused(tmp_path: Path) -> None:
    client, settings, _ = _client(tmp_path)
    huge = json.dumps({"endpoint": f"{FCM}{'a' * 40000}", "keys": KEYS})
    r = client.post(SUBSCRIBE, content=huge, headers={**CSRF, "content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"
    assert _rows(settings, 1) == []
    junk = client.post(
        SUBSCRIBE, content=b"x" * 40000, headers={**CSRF, "content-type": "application/json"}
    )
    assert junk.status_code == 413 and _rows(settings, 1) == []


def test_unsubscribe_and_status_are_scoped_to_the_caller(tmp_path: Path) -> None:
    admin, settings, sender = _client(tmp_path)
    ana = _ana(settings, tmp_path, sender)
    assert ana.post(SUBSCRIBE, json=_body("ana-phone"), headers=CSRF).status_code == 204
    endpoint = {"endpoint": f"{FCM}ana-phone"}
    assert admin.post("/api/v1/push/status", json=endpoint, headers=CSRF).json() == {
        "subscribed": False
    }
    assert ana.post("/api/v1/push/status", json=endpoint, headers=CSRF).json() == {
        "subscribed": True
    }
    # The admin cannot remove Ana's device by knowing the endpoint.
    assert admin.post("/api/v1/push/unsubscribe", json=endpoint, headers=CSRF).status_code == 204
    assert len(_rows(settings, 2)) == 1
    assert ana.post("/api/v1/push/unsubscribe", json=endpoint, headers=CSRF).status_code == 204
    assert _rows(settings, 2) == []


def test_a_missing_endpoint_is_a_validation_error(tmp_path: Path) -> None:
    client, _, _ = _client(tmp_path)
    for path in ("/api/v1/push/unsubscribe", "/api/v1/push/status"):
        r = client.post(path, json={}, headers=CSRF)
        assert r.status_code == 400 and "endpoint" in r.json()["error"]["fields"]


def test_the_test_push_without_a_device_is_a_409_in_portuguese(tmp_path: Path) -> None:
    client, _, sender = _client(tmp_path)
    r = client.post("/api/v1/push/test", headers=CSRF)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_device"
    assert "Nenhum aparelho" in r.json()["error"]["message"] and sender.sent == []


def test_the_test_push_reaches_only_the_callers_devices(tmp_path: Path) -> None:
    client, settings, sender = _client(tmp_path)
    _seed(settings, 1, "mine")
    _seed(settings, 2, "someone-else")
    r = client.post("/api/v1/push/test", headers=CSRF)
    assert r.status_code == 200 and "enviada" in r.json()["message"]
    assert [e for e, _ in sender.sent] == [f"{FCM}mine"]
    assert json.loads(sender.sent[0][1])["url"] == "/alerts"


def test_a_failing_test_push_is_a_502_that_does_not_leak_the_endpoint(tmp_path: Path) -> None:
    failing = FakePushSender({f"{FCM}mine": PushFailed("status_500")})
    client, settings, _ = _client(tmp_path, sender=failing)
    _seed(settings, 1, "mine")
    r = client.post("/api/v1/push/test", headers=CSRF)
    assert r.status_code == 502 and r.json()["error"]["code"] == "push_failed"
    assert "mine" not in r.text and FCM not in r.text
