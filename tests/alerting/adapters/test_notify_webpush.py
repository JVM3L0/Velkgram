import json
import logging
from datetime import UTC, datetime

import pytest

from tests.fakes.push_sender import FakePushSender
from tests.fakes.push_subscriptions import InMemoryPushSubscriptionStore
from velkgram.alerting import AlertMessage, NotConfigured, NotifierError
from velkgram.alerting.adapters.notify_webpush import WebPushNotifier
from velkgram.alerting.domain.push import PushSubscription
from velkgram.alerting.ports.push_sender import PushFailed, PushGone

T0 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
MSG = AlertMessage("RTX 4060", "oferta", 150000, "Promos", None, None, title="Placa RTX", user_id=1)
FCM = "https://fcm.googleapis.com/fcm/send/"
SECRETS = ("p256dh-SECRET", "auth-SECRET", "endpoint-SECRET")


def _sub(user_id: int, name: str) -> PushSubscription:
    return PushSubscription(
        id=None,
        user_id=user_id,
        endpoint=f"{FCM}{name}-endpoint-SECRET",
        p256dh="p256dh-SECRET",
        auth="auth-SECRET",
        created_at=T0,
    )


def _endpoint(name: str) -> str:
    return f"{FCM}{name}-endpoint-SECRET"


class FakeActiveUsers:
    def __init__(self, *ids: int) -> None:
        self.ids = set(ids)

    def is_active(self, user_id: int) -> bool:
        return user_id in self.ids


def _make(
    *names: str,
    outcomes: dict[str, Exception | None] | None = None,
    delay_s: float = 0.0,
    active: FakeActiveUsers | None = None,
) -> tuple[WebPushNotifier, FakePushSender, InMemoryPushSubscriptionStore]:
    store = InMemoryPushSubscriptionStore()
    for name in names:
        store.add(_sub(1, name))
    sender = FakePushSender(outcomes, delay_s)
    users = active if active is not None else FakeActiveUsers(1, 2)
    return WebPushNotifier(sender, store, users, timeout_s=0.1), sender, store


async def test_sends_the_payload_to_every_device_of_the_user() -> None:
    notifier, sender, store = _make("a", "b")
    store.add(_sub(2, "other-user"))
    await notifier.notify(MSG)
    assert sorted(e for e, _ in sender.sent) == [_endpoint("a"), _endpoint("b")]
    payload = json.loads(sender.sent[0][1])
    assert payload["title"] == "RTX 4060" and payload["url"] == "/alerts"


async def test_no_subscription_is_not_configured() -> None:
    notifier, sender, _ = _make()
    with pytest.raises(NotConfigured):
        await notifier.notify(MSG)
    assert sender.sent == []


async def test_a_gone_device_is_removed_and_the_others_still_get_it() -> None:
    notifier, sender, store = _make("a", "b", outcomes={_endpoint("a"): PushGone("gone")})
    await notifier.notify(MSG)
    assert [e for e, _ in sender.sent] == [_endpoint("b")]
    assert [s.endpoint for s in store.for_user(1)] == [_endpoint("b")]


async def test_every_device_failing_raises_and_keeps_the_rows() -> None:
    notifier, _, store = _make(
        "a", "b", outcomes={_endpoint("a"): PushFailed("status_500"), _endpoint("b"): OSError("x")}
    )
    with pytest.raises(NotifierError) as exc:
        await notifier.notify(MSG)
    assert not isinstance(exc.value, NotConfigured)
    assert len(store.for_user(1)) == 2


async def test_when_the_last_device_is_gone_the_send_fails_and_the_row_is_removed() -> None:
    notifier, _, store = _make("a", outcomes={_endpoint("a"): PushGone("gone")})
    with pytest.raises(NotifierError) as exc:
        await notifier.notify(MSG)
    assert not isinstance(exc.value, NotConfigured)
    assert store.for_user(1) == []


async def test_a_slow_device_counts_as_failed() -> None:
    notifier, _, store = _make("a", delay_s=0.5)
    with pytest.raises(NotifierError):
        await notifier.notify(MSG)
    assert len(store.for_user(1)) == 1


async def test_a_stored_endpoint_outside_the_allowlist_is_never_called_and_is_removed() -> None:
    notifier, sender, store = _make("a")
    store.add(PushSubscription(None, 1, "https://evil.example/x-endpoint-SECRET", "k", "a", T0))
    await notifier.notify(MSG)
    assert [e for e, _ in sender.sent] == [_endpoint("a")]
    assert [s.endpoint for s in store.for_user(1)] == [_endpoint("a")]


async def test_only_disallowed_endpoints_means_not_configured() -> None:
    notifier, sender, store = _make()
    store.add(PushSubscription(None, 1, "http://169.254.169.254/x", "k", "a", T0))
    with pytest.raises(NotConfigured):
        await notifier.notify(MSG)
    assert sender.sent == [] and store.for_user(1) == []


async def test_failures_never_leak_subscription_data(caplog: pytest.LogCaptureFixture) -> None:
    leaky = PushFailed(f"failed for {_endpoint('a')} p256dh-SECRET auth-SECRET")
    notifier, _, _ = _make(
        "a", "b", outcomes={_endpoint("a"): leaky, _endpoint("b"): OSError(_endpoint("b"))}
    )
    with caplog.at_level(logging.DEBUG), pytest.raises(NotifierError) as exc:
        await notifier.notify(MSG)
    chain: list[BaseException] = []
    err: BaseException | None = exc.value
    while err is not None:
        chain.append(err)
        err = err.__cause__ or err.__context__
    texts = [str(e) for e in chain] + [r.getMessage() for r in caplog.records]
    texts += [repr(vars(r)) for r in caplog.records]
    for secret in SECRETS:
        assert not any(secret in t for t in texts), secret


async def test_system_messages_are_ignored() -> None:
    notifier, sender, _ = _make("a")
    await notifier.notify_system("Velkgram parou")
    assert sender.sent == []


def test_the_notifier_exposes_its_budget_for_the_retry_service() -> None:
    notifier, _, _ = _make("a")
    assert notifier.attempt_timeout == 0.1


async def test_a_disabled_or_unknown_user_gets_no_push_even_with_devices() -> None:
    notifier, sender, store = _make("a", active=FakeActiveUsers())  # nobody is active
    with pytest.raises(NotConfigured):
        await notifier.notify(MSG)
    assert sender.sent == []
    assert len(store.for_user(1)) == 1  # the rows stay: the user may be enabled again


async def test_a_rejected_push_logs_the_status_so_a_key_mismatch_is_visible(
    caplog: pytest.LogCaptureFixture,
) -> None:
    notifier, _, store = _make("a", outcomes={_endpoint("a"): PushFailed("status_403", status=403)})
    with caplog.at_level(logging.WARNING), pytest.raises(NotifierError):
        await notifier.notify(MSG)
    device_logs = [r for r in caplog.records if r.getMessage() == "push_device_failed"]
    assert [getattr(r, "status", None) for r in device_logs] == [403]
    assert len(store.for_user(1)) == 1  # a rejected key is not proof the device is gone
