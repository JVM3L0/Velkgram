from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from pywebpush import WebPushException

from velkgram.alerting.adapters import push_pywebpush
from velkgram.alerting.adapters.push_pywebpush import PyWebPushSender
from velkgram.alerting.adapters.vapid_keys import generate_vapid_keys
from velkgram.alerting.domain.push import PushSubscription
from velkgram.alerting.ports.push_sender import PushFailed, PushGone

SUB = PushSubscription(
    None, 1, "https://fcm.googleapis.com/fcm/send/SECRET-EP", "p256-SECRET", "auth-SECRET",
    datetime(2026, 12, 2, tzinfo=UTC),
)  # fmt: skip
SUBJECT = "mailto:owner@example.com"


def _sender() -> PyWebPushSender:
    private, _ = generate_vapid_keys()
    return PyWebPushSender(private, SUBJECT)


def test_send_passes_the_subscription_payload_and_a_two_hour_ttl(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(push_pywebpush, "webpush", lambda **kw: calls.append(kw))
    _sender().send(SUB, '{"title": "x"}')
    [call] = calls
    assert call["subscription_info"] == {
        "endpoint": SUB.endpoint,
        "keys": {"p256dh": SUB.p256dh, "auth": SUB.auth},
    }
    assert call["data"] == '{"title": "x"}'
    assert call["vapid_claims"] == {"sub": SUBJECT}
    assert call["ttl"] == 7200  # a deal alert that is hours old is noise
    assert call["timeout"] == 8.0


@pytest.mark.parametrize("status", [404, 410])
def test_gone_statuses_raise_push_gone(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    def boom(**_: Any) -> None:
        raise WebPushException("gone", response=SimpleNamespace(status_code=status))

    monkeypatch.setattr(push_pywebpush, "webpush", boom)
    with pytest.raises(PushGone):
        _sender().send(SUB, "{}")


def test_other_failures_raise_push_failed_without_leaking_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(**_: Any) -> None:
        raise WebPushException(
            f"Push failed: {SUB.endpoint} {SUB.p256dh} {SUB.auth}",
            response=SimpleNamespace(status_code=500),
        )

    monkeypatch.setattr(push_pywebpush, "webpush", boom)
    with pytest.raises(PushFailed) as exc:
        _sender().send(SUB, "{}")
    chain: list[BaseException] = []
    err: BaseException | None = exc.value
    while err is not None:
        chain.append(err)
        err = err.__cause__ or err.__context__
    for secret in ("SECRET-EP", "p256-SECRET", "auth-SECRET"):
        assert not any(secret in str(e) for e in chain), secret


def test_network_errors_and_missing_responses_raise_push_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_response(**_: Any) -> None:
        raise WebPushException("no response")

    monkeypatch.setattr(push_pywebpush, "webpush", no_response)
    with pytest.raises(PushFailed):
        _sender().send(SUB, "{}")

    def offline(**_: Any) -> None:
        raise ConnectionError(SUB.endpoint)

    monkeypatch.setattr(push_pywebpush, "webpush", offline)
    with pytest.raises(PushFailed) as exc:
        _sender().send(SUB, "{}")
    assert "SECRET-EP" not in str(exc.value) and exc.value.__cause__ is None


def test_a_bad_private_key_is_rejected_at_construction() -> None:
    with pytest.raises(ValueError):
        PyWebPushSender("not-a-key", SUBJECT)


def test_the_http_timeout_follows_the_one_given(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(push_pywebpush, "webpush", lambda **kw: calls.append(kw))
    private, _ = generate_vapid_keys()
    PyWebPushSender(private, SUBJECT, timeout_s=4.0).send(SUB, "{}")
    assert calls[0]["timeout"] == 4.0


@pytest.mark.parametrize("status", [401, 403, 500])
def test_push_failed_carries_the_http_status(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    def boom(**_: Any) -> None:
        raise WebPushException("x", response=SimpleNamespace(status_code=status))

    monkeypatch.setattr(push_pywebpush, "webpush", boom)
    with pytest.raises(PushFailed) as exc:
        _sender().send(SUB, "{}")
    assert exc.value.status == status


def test_push_failed_without_a_response_has_no_status(monkeypatch: pytest.MonkeyPatch) -> None:
    def offline(**_: Any) -> None:
        raise ConnectionError("down")

    monkeypatch.setattr(push_pywebpush, "webpush", offline)
    with pytest.raises(PushFailed) as exc:
        _sender().send(SUB, "{}")
    assert exc.value.status is None
