import asyncio
import logging

import pytest

from tests.fakes.notifier import FakeNotifier
from velkgram.alerting import AlertMessage, NotConfigured, NotifierError
from velkgram.alerting.services.fanout import FanOutNotifier
from velkgram.alerting.services.notify import send_with_retry

MSG = AlertMessage("RTX 4060", "oferta", 150000, "Promos", None, None, user_id=7)


class RaisingNotifier(FakeNotifier):
    def __init__(self, error: Exception) -> None:
        super().__init__()
        self._error = error

    async def notify(self, message: AlertMessage) -> None:
        self.calls += 1
        raise self._error


def _fan(push: FakeNotifier, telegram: FakeNotifier) -> FanOutNotifier:
    return FanOutNotifier(telegram, push)


async def test_a_user_with_devices_gets_push_only() -> None:
    push, telegram = FakeNotifier(), FakeNotifier()
    await _fan(push, telegram).notify(MSG)
    assert push.sent == [MSG] and telegram.calls == 0


async def test_a_user_without_devices_gets_telegram(caplog: pytest.LogCaptureFixture) -> None:
    push, telegram = RaisingNotifier(NotConfigured("no_subscription")), FakeNotifier()
    with caplog.at_level(logging.WARNING):
        await _fan(push, telegram).notify(MSG)
    assert telegram.sent == [MSG]
    assert caplog.records == []  # the normal case for Telegram-only users is not a warning


async def test_when_every_device_fails_telegram_gets_it_and_a_warning_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    push, telegram = RaisingNotifier(NotifierError("push_failed")), FakeNotifier()
    with caplog.at_level(logging.WARNING):
        await _fan(push, telegram).notify(MSG)
    assert telegram.sent == [MSG]
    assert [r.getMessage() for r in caplog.records] == ["push_fallback_to_telegram"]


async def test_an_unexpected_push_error_never_blocks_telegram() -> None:
    push, telegram = RaisingNotifier(RuntimeError("bug")), FakeNotifier()
    await _fan(push, telegram).notify(MSG)
    assert telegram.sent == [MSG]


async def test_when_push_and_telegram_both_fail_the_telegram_error_surfaces() -> None:
    push = RaisingNotifier(NotifierError("push_failed"))
    telegram = FakeNotifier(fail_times=1)
    with pytest.raises(NotifierError, match="boom 1"):
        await _fan(push, telegram).notify(MSG)


async def test_no_device_and_no_chat_is_not_configured() -> None:
    push = RaisingNotifier(NotConfigured("no_subscription"))
    telegram = RaisingNotifier(NotConfigured("no_chat"))
    with pytest.raises(NotConfigured):
        await _fan(push, telegram).notify(MSG)


async def test_a_delivered_push_ignores_a_broken_telegram() -> None:
    push, telegram = FakeNotifier(), RaisingNotifier(NotifierError("down"))
    await _fan(push, telegram).notify(MSG)
    assert push.sent == [MSG] and telegram.calls == 0


async def test_system_messages_go_to_telegram_only() -> None:
    push, telegram = FakeNotifier(), FakeNotifier()
    await _fan(push, telegram).notify_system("Velkgram parou")
    assert telegram.system == ["Velkgram parou"] and push.system == []


class _Budgeted(FakeNotifier):
    def __init__(self, attempt_timeout: float | None, sleep_s: float = 0.0, fail: bool = False):
        super().__init__()
        if attempt_timeout is not None:
            self.attempt_timeout = attempt_timeout
        self._sleep_s = sleep_s
        self._fail = fail

    async def notify(self, message: AlertMessage) -> None:
        await asyncio.sleep(self._sleep_s)
        if self._fail:
            raise NotifierError("push_failed")
        await super().notify(message)


def test_the_attempt_budget_is_the_push_budget_plus_telegrams() -> None:
    assert FanOutNotifier(_Budgeted(10.0), _Budgeted(5.0)).attempt_timeout == 15.0


def test_a_telegram_notifier_without_a_budget_counts_as_the_default() -> None:
    assert FanOutNotifier(_Budgeted(None), _Budgeted(5.0)).attempt_timeout == 5.0 + 1.5


def test_a_push_notifier_without_a_budget_counts_as_the_default() -> None:
    assert FanOutNotifier(_Budgeted(2.0), _Budgeted(None)).attempt_timeout == 2.0 + 1.5


async def test_a_slow_failing_push_still_leaves_time_for_the_telegram_fallback() -> None:
    push = _Budgeted(0.2, sleep_s=0.05, fail=True)
    telegram = _Budgeted(0.2, sleep_s=0.05)
    fan = FanOutNotifier(telegram, push)
    # Explicit tiny default: only the notifier's own (summed) budget can make this pass.
    ok, attempts, error = await send_with_retry(fan, MSG, delays=(), attempt_timeout=0.01)
    assert (ok, attempts, error) == (True, 1, None)
    assert telegram.sent == [MSG]
