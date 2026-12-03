from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from tests.ingestion.adapters.conftest import Stack
from velkgram.ingestion import DailyCount, Heartbeat, IngestionQueries, MessageText
from velkgram.shared.events import MessageData

D1 = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
D2 = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)
T0 = D1


def _msg(channel_id: int, message_id: int, when: datetime, text: str = "t") -> MessageData:
    return MessageData(
        channel_id, message_id, when, when, text, (), None, None, None, False, "live"
    )


def _seed(stack: Stack) -> IngestionQueries:
    repo = stack.repo
    repo.add(_msg(1, 1, D1, "a"))
    repo.add(_msg(1, 2, D1 + timedelta(hours=1), "b"))
    repo.add(_msg(2, 1, D1, "c"))
    repo.add(_msg(1, 3, D2, "d"))
    repo.add(replace(_msg(1, 4, D2), date=D2 + timedelta(hours=14)))
    return stack.queries


def test_daily_counts_per_day_and_channel(stack: Stack) -> None:
    q = _seed(stack)
    assert q.daily_message_counts(date(2026, 11, 3), date(2026, 11, 4)) == [
        DailyCount(date(2026, 11, 3), 1, 2),
        DailyCount(date(2026, 11, 3), 2, 1),
        DailyCount(date(2026, 11, 4), 1, 1),
    ]
    assert q.daily_message_counts(date(2026, 11, 4), date(2026, 11, 4)) == [
        DailyCount(date(2026, 11, 4), 1, 1)
    ]


def test_daily_counts_use_utc_date_of_message_date(stack: Stack) -> None:
    q = _seed(stack)
    counts = q.daily_message_counts(date(2026, 11, 5), date(2026, 11, 5))
    assert counts == [DailyCount(date(2026, 11, 5), 1, 1)]


def test_texts_between_bounds(stack: Stack) -> None:
    q = _seed(stack)
    got = list(q.texts_between(date(2026, 11, 3), date(2026, 11, 3)))
    assert got == [
        MessageText(date(2026, 11, 3), 1, 1, "a"),
        MessageText(date(2026, 11, 3), 1, 2, "b"),
        MessageText(date(2026, 11, 3), 2, 1, "c"),
    ]
    both = list(q.texts_between(date(2026, 11, 4), date(2026, 11, 5)))
    assert [t.message_id for t in both] == [3, 4]
    assert list(q.texts_between(date(2026, 11, 6), date(2026, 11, 7))) == []


def test_heartbeat(stack: Stack) -> None:
    q = stack.queries
    assert q.heartbeat() is None
    hb = Heartbeat(D1, "reconnecting", None, 3, 1)
    stack.repo.write_heartbeat(hb)
    assert q.heartbeat() == hb


def test_last_message_at(stack: Stack) -> None:
    q = _seed(stack)
    got = q.last_message_at([1, 2, 3])
    assert got == {1: D2 + timedelta(hours=14), 2: D1}
    assert q.last_message_at([]) == {}
