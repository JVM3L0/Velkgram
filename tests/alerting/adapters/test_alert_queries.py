from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from tests.alerting.adapters.conftest import Stack
from velkgram.alerting import (
    Alert,
    AlertKind,
    AlertStatus,
    DailyAlerts,
    DailySuppressions,
    LatencySample,
    SuppressionRule,
)
from velkgram.alerting.ports.queries import AlertQueries

D1 = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
D2 = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)


def _alert(
    channel_id: int,
    message_id: int,
    when: datetime,
    status: AlertStatus = AlertStatus.sent,
    tg: int = 800,
    internal: int = 40,
) -> Alert:
    return Alert(
        id=None,
        wish_id=1,
        channel_id=channel_id,
        message_id=message_id,
        price_cents=1000,
        price_unknown=False,
        dedup_keys=("wp:1:1000",),
        status=status,
        attempts=1,
        delayed_minutes=None,
        created_at=when,
        sent_at=None,
        latency_telegram_ms=tg,
        latency_internal_ms=internal,
        last_error=None,
    )


@pytest.fixture
def seeded(stack: Stack) -> AlertQueries:
    repo = stack.repo
    repo.add(_alert(1, 1, D1))
    repo.add(_alert(1, 2, D1 + timedelta(hours=1), AlertStatus.failed, tg=900, internal=50))
    repo.add(_alert(2, 1, D1, AlertStatus.expired))
    repo.add(_alert(1, 3, D2))
    # 23:59:59.999999 and 00:00 UTC land on different days
    repo.add(_alert(3, 1, datetime(2026, 11, 3, 23, 59, 59, 999999, tzinfo=UTC)))
    repo.add(_alert(3, 2, datetime(2026, 11, 4, 0, 0, tzinfo=UTC)))
    return stack.queries


def test_history_newest_first_with_paging(seeded: AlertQueries) -> None:
    page = seeded.history(limit=3, offset=0)
    assert [(a.channel_id, a.message_id) for a in page] == [(1, 3), (3, 2), (3, 1)]
    rest = seeded.history(limit=10, offset=3)
    assert (rest[0].channel_id, rest[0].message_id) == (1, 2)
    assert len(rest) == 3
    assert all(a.id is not None for a in page)


def test_recent_failures_failed_or_expired(seeded: AlertQueries) -> None:
    result = seeded.recent_failures(10)
    assert [(a.channel_id, a.message_id, a.status) for a in result] == [
        (1, 2, AlertStatus.failed),
        (2, 1, AlertStatus.expired),
    ]
    assert len(seeded.recent_failures(1)) == 1


def test_daily_alert_counts_group_by_day_and_channel(seeded: AlertQueries) -> None:
    result = seeded.daily_alert_counts(date(2026, 11, 3), date(2026, 11, 4))
    assert result == [
        DailyAlerts(date(2026, 11, 3), 1, 2, 1),
        DailyAlerts(date(2026, 11, 3), 2, 1, 1),
        DailyAlerts(date(2026, 11, 3), 3, 1, 0),
        DailyAlerts(date(2026, 11, 4), 1, 1, 0),
        DailyAlerts(date(2026, 11, 4), 3, 1, 0),
    ]


def test_daily_alert_counts_range_is_inclusive_of_until_day(seeded: AlertQueries) -> None:
    result = seeded.daily_alert_counts(date(2026, 11, 4), date(2026, 11, 4))
    assert {r.day for r in result} == {date(2026, 11, 4)}
    assert seeded.daily_alert_counts(date(2026, 11, 5), date(2026, 11, 6)) == []


def test_daily_suppressions_and_suppressed_messages(stack: Stack) -> None:
    repo = stack.repo
    repo.add_suppression(1, 1, 1, SuppressionRule.origin, 5, D1)
    repo.add_suppression(1, 2, 1, SuppressionRule.origin, 5, D1)
    repo.add_suppression(1, 3, 1, SuppressionRule.wish_price, 5, D1)
    repo.add_suppression(1, 3, 2, SuppressionRule.wish_text, 5, D1)
    repo.add_suppression(2, 1, 1, SuppressionRule.origin, 5, D2)
    queries = stack.queries
    assert queries.daily_suppressions(date(2026, 11, 3), date(2026, 11, 4)) == [
        DailySuppressions(date(2026, 11, 3), 1, SuppressionRule.origin, 2),
        DailySuppressions(date(2026, 11, 3), 1, SuppressionRule.wish_price, 1),
        DailySuppressions(date(2026, 11, 3), 1, SuppressionRule.wish_text, 1),
        DailySuppressions(date(2026, 11, 4), 2, SuppressionRule.origin, 1),
    ]
    assert queries.suppressed_messages(date(2026, 11, 3), date(2026, 11, 3)) == {
        (1, 1),
        (1, 2),
        (1, 3),
    }
    assert queries.suppressed_messages(date(2026, 11, 4), date(2026, 11, 4)) == {(2, 1)}


def test_latency_samples(seeded: AlertQueries) -> None:
    result = seeded.latency_samples(date(2026, 11, 3), date(2026, 11, 3))
    assert LatencySample(date(2026, 11, 3), 1, 900, 50) in result
    assert len(result) == 4
    assert all(r.day == date(2026, 11, 3) for r in result)


def test_history_uses_stored_alert_round_trip(stack: Stack) -> None:
    repo = stack.repo
    stored = repo.add(replace(_alert(1, 1, D1), dedup_keys=("a", "b")))
    assert stack.queries.history(1, 0) == [stored]


def test_latency_samples_exclude_coupon_alerts_but_daily_counts_include_them(
    stack: Stack,
) -> None:
    repo = stack.repo
    repo.add(_alert(-1001, 1, D1))
    repo.add(replace(_alert(-1001, 2, D1), kind=AlertKind.coupon, dedup_keys=("wcc:1:s:A",)))
    q = stack.queries
    assert len(q.latency_samples(D1.date(), D1.date())) == 1
    assert q.daily_alert_counts(D1.date(), D1.date())[0].alerts == 2


def test_history_can_be_limited_to_some_wishes(stack: Stack) -> None:
    repo = stack.repo
    repo.add(replace(_alert(1, 1, D1), wish_id=1))
    repo.add(replace(_alert(1, 2, D1), wish_id=2, dedup_keys=("k2",)))
    repo.add(replace(_alert(1, 3, D1), wish_id=3, dedup_keys=("k3",)))
    q = stack.queries
    assert [a.message_id for a in q.history(10, 0, wish_ids=[2, 3])] == [3, 2]
    assert [a.message_id for a in q.history(10, 0, wish_ids=[1])] == [1]
    assert q.history(10, 0, wish_ids=[]) == []  # a user with no wishes sees nothing
    assert len(q.history(10, 0)) == 3  # no filter: everything, as before


def test_history_before_keeps_pages_stable_while_new_alerts_arrive(
    seeded: AlertQueries, stack: Stack
) -> None:
    first = seeded.history(limit=3, offset=0)
    last = first[-1]
    assert last.id is not None
    stack.repo.add(_alert(9, 9, D2 + timedelta(days=5)))  # a newer alert lands in between
    rest = seeded.history(limit=10, offset=0, before=(last.created_at, last.id))
    assert [(a.channel_id, a.message_id) for a in rest] == [(1, 2), (2, 1), (1, 1)]
    assert all((a.created_at, a.id or 0) < (last.created_at, last.id) for a in rest)


def test_history_before_combines_with_the_wish_filter(seeded: AlertQueries) -> None:
    newest = seeded.history(limit=1, offset=0)[0]
    assert newest.id is not None
    older = seeded.history(10, 0, wish_ids=[1], before=(newest.created_at, newest.id))
    assert {a.wish_id for a in older} == {1}
