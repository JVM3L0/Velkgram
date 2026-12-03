import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.fakes.clock import FakeClock
from tests.fakes.push_sender import FakePushSender
from velkgram.accounts import Role, User
from velkgram.accounts.adapters.sqlite.repository import SqliteUserRepository
from velkgram.alerting import AlertMessage
from velkgram.alerting.adapters.notify_log import LogNotifier
from velkgram.alerting.adapters.sqlite.push_subscriptions import SqlitePushSubscriptionStore
from velkgram.alerting.adapters.vapid_keys import generate_vapid_keys
from velkgram.alerting.domain.push import PushSubscription
from velkgram.alerting.services.fanout import FanOutNotifier
from velkgram.apps.collector.main import build_notifier
from velkgram.apps.storage import MIGRATION_PACKAGES
from velkgram.shared.config import Settings
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
MSG = AlertMessage("RTX 4060", "oferta", 150000, "Promos", None, None, user_id=1)
ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc"


def _conn(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "v.db")
    apply_migrations(conn, MIGRATION_PACKAGES)
    return conn


def _settings(tmp_path: Path, *, push: bool) -> Settings:
    private, public = generate_vapid_keys()
    return Settings(
        db_path=tmp_path / "v.db",
        vapid_private_key=private if push else None,
        vapid_public_key=public if push else None,
        vapid_subject="mailto:owner@example.com" if push else None,
    )


def test_without_vapid_keys_the_notifier_is_exactly_what_it_was(tmp_path: Path) -> None:
    notifier, bot, holder = build_notifier(
        _settings(tmp_path, push=False), _conn(tmp_path), FakeClock(NOW)
    )
    assert isinstance(notifier, LogNotifier) and bot is None and holder is None


def test_with_vapid_keys_the_notifier_is_wrapped_in_the_fanout(tmp_path: Path) -> None:
    notifier, _, _ = build_notifier(
        _settings(tmp_path, push=True),
        _conn(tmp_path),
        FakeClock(NOW),
        push_sender=FakePushSender(),
    )
    assert isinstance(notifier, FanOutNotifier)


def test_the_real_sender_is_built_from_the_settings_when_none_is_injected(
    tmp_path: Path,
) -> None:
    notifier, _, _ = build_notifier(_settings(tmp_path, push=True), _conn(tmp_path), FakeClock(NOW))
    assert isinstance(notifier, FanOutNotifier)


async def test_a_subscribed_user_gets_push_and_others_fall_back_to_the_primary_notifier(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    conn = _conn(tmp_path)
    sender = FakePushSender()
    notifier, _, _ = build_notifier(
        _settings(tmp_path, push=True), conn, FakeClock(NOW), push_sender=sender
    )
    # user 2 is subscribed, user 1 is not
    repo = SqliteUserRepository(conn)
    repo.add(User(None, "ana", "x", Role.USER, None, True, NOW))
    SqlitePushSubscriptionStore(conn).add(PushSubscription(None, 2, ENDPOINT, "k", "a", NOW))
    with caplog.at_level(logging.INFO):
        await notifier.notify(MSG)  # user 1: no device -> the primary (log) notifier
        await notifier.notify(AlertMessage("SSD", "oferta", 30000, "Promos", None, None, user_id=2))
    assert [e for e, _ in sender.sent] == [ENDPOINT]
    assert [r.getMessage() for r in caplog.records].count("alert_notified") == 1


async def test_a_disabled_user_with_a_device_is_not_pushed(tmp_path: Path) -> None:
    from dataclasses import replace

    conn = _conn(tmp_path)
    sender = FakePushSender()
    notifier, _, _ = build_notifier(
        _settings(tmp_path, push=True), conn, FakeClock(NOW), push_sender=sender
    )
    repo = SqliteUserRepository(conn)
    repo.add(User(None, "ana", "x", Role.USER, None, True, NOW))
    SqlitePushSubscriptionStore(conn).add(PushSubscription(None, 2, ENDPOINT, "k", "a", NOW))
    ana = repo.get(2)
    assert ana is not None
    repo.update(replace(ana, enabled=False))
    await notifier.notify(AlertMessage("SSD", "oferta", 30000, "Promos", None, None, user_id=2))
    assert sender.sent == []


def test_the_http_timeout_stays_below_the_notifier_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from velkgram.apps.collector import main as collector_main

    seen: dict[str, object] = {}

    class Spy(collector_main.PyWebPushSender):
        def __init__(self, private_key: str, subject: str, timeout_s: float = 8.0) -> None:
            seen["timeout_s"] = timeout_s
            super().__init__(private_key, subject, timeout_s)

    monkeypatch.setattr(collector_main, "PyWebPushSender", Spy)
    build_notifier(_settings(tmp_path, push=True), _conn(tmp_path), FakeClock(NOW))
    timeout = seen["timeout_s"]
    assert isinstance(timeout, float) and timeout < collector_main.PUSH_TIMEOUT_S
