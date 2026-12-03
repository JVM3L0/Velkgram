from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine

from tests.fakes.push_subscriptions import InMemoryPushSubscriptionStore
from velkgram.alerting.adapters.postgres.push_subscriptions import PostgresPushSubscriptionStore
from velkgram.alerting.adapters.sqlite.push_subscriptions import SqlitePushSubscriptionStore
from velkgram.alerting.domain.push import MAX_SUBSCRIPTIONS_PER_USER, PushSubscription
from velkgram.alerting.ports.push_subscriptions import PushSubscriptionStore
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations

T0 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


@pytest.fixture(params=["memory", "sqlite", "postgres"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[PushSubscriptionStore]:
    if request.param == "memory":
        yield InMemoryPushSubscriptionStore()
        return
    if request.param == "postgres":
        engine: Engine = request.getfixturevalue("pg_engine")
        yield PostgresPushSubscriptionStore(engine)
        return
    conn = connect(tmp_path / "t.db")
    apply_migrations(conn, ["velkgram.shared", "velkgram.alerting"])
    yield SqlitePushSubscriptionStore(conn)
    conn.close()


def _sub(user_id: int, n: int, *, at: datetime = T0) -> PushSubscription:
    return PushSubscription(
        id=None,
        user_id=user_id,
        endpoint=f"https://fcm.googleapis.com/fcm/send/{n}",
        p256dh=f"p256dh-{n}",
        auth=f"auth-{n}",
        created_at=at,
    )


def test_add_and_list_for_the_owner_only(store: PushSubscriptionStore) -> None:
    store.add(_sub(1, 1))
    store.add(_sub(2, 2))
    mine = store.for_user(1)
    assert [(s.user_id, s.endpoint, s.p256dh, s.auth, s.created_at) for s in mine] == [
        (1, "https://fcm.googleapis.com/fcm/send/1", "p256dh-1", "auth-1", T0)
    ]
    assert mine[0].id is not None
    assert [s.user_id for s in store.for_user(2)] == [2]
    assert store.for_user(3) == []


def test_same_endpoint_is_an_upsert_and_moves_to_the_caller(store: PushSubscriptionStore) -> None:
    store.add(_sub(1, 1))
    first_id = store.for_user(1)[0].id
    refreshed = PushSubscription(
        id=None,
        user_id=2,
        endpoint="https://fcm.googleapis.com/fcm/send/1",
        p256dh="new-key",
        auth="new-auth",
        created_at=T0 + timedelta(minutes=1),
    )
    store.add(refreshed)
    assert store.for_user(1) == []
    [row] = store.for_user(2)
    assert row.id == first_id
    assert (row.p256dh, row.auth) == ("new-key", "new-auth")


def test_remove_works_only_for_the_owner(store: PushSubscriptionStore) -> None:
    store.add(_sub(1, 1))
    endpoint = "https://fcm.googleapis.com/fcm/send/1"
    assert store.remove(2, endpoint) is False
    assert store.has_endpoint(1, endpoint)
    assert store.remove(1, endpoint) is True
    assert not store.has_endpoint(1, endpoint)
    assert store.remove(1, endpoint) is False


def test_remove_endpoint_drops_it_for_any_owner(store: PushSubscriptionStore) -> None:
    store.add(_sub(1, 1))
    store.remove_endpoint("https://fcm.googleapis.com/fcm/send/1")
    store.remove_endpoint("https://fcm.googleapis.com/fcm/send/unknown")  # no error
    assert store.for_user(1) == []


def test_has_endpoint_is_scoped_to_the_user(store: PushSubscriptionStore) -> None:
    store.add(_sub(1, 1))
    endpoint = "https://fcm.googleapis.com/fcm/send/1"
    assert store.has_endpoint(1, endpoint)
    assert not store.has_endpoint(2, endpoint)
    assert not store.has_endpoint(1, "https://fcm.googleapis.com/fcm/send/other")


def test_the_cap_drops_the_oldest_subscription(store: PushSubscriptionStore) -> None:
    for n in range(MAX_SUBSCRIPTIONS_PER_USER + 1):
        store.add(_sub(1, n, at=T0 + timedelta(minutes=n)))
    store.add(_sub(2, 99))  # another user is never affected
    endpoints = {s.endpoint for s in store.for_user(1)}
    assert len(endpoints) == MAX_SUBSCRIPTIONS_PER_USER
    assert "https://fcm.googleapis.com/fcm/send/0" not in endpoints
    assert f"https://fcm.googleapis.com/fcm/send/{MAX_SUBSCRIPTIONS_PER_USER}" in endpoints
    assert len(store.for_user(2)) == 1


def test_postgres_cap_holds_under_concurrent_adds(pg_engine: Engine) -> None:
    from concurrent.futures import ThreadPoolExecutor

    store = PostgresPushSubscriptionStore(pg_engine)
    total = MAX_SUBSCRIPTIONS_PER_USER + 6
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: store.add(_sub(1, n, at=T0 + timedelta(seconds=n))), range(total)))
    assert len(store.for_user(1)) == MAX_SUBSCRIPTIONS_PER_USER
