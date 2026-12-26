import asyncio
from datetime import UTC, datetime

from tests.fakes.clock import FakeClock
from tests.fakes.repositories import InMemoryMessageRepository
from velkgram.ingestion.services.connection import ConnectionWatcher
from velkgram.ingestion.services.heartbeat import HeartbeatWriter

NOW = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)


async def test_watcher_marks_reconnecting_then_backfills_once_on_recovery() -> None:
    repo = InMemoryMessageRepository()
    state = {"up": True}
    recovered = 0

    async def on_recovered() -> None:
        nonlocal recovered
        recovered += 1

    w = ConnectionWatcher(lambda: state["up"], HeartbeatWriter(repo, FakeClock(NOW)), on_recovered)
    await w.tick()
    hb = repo.read_heartbeat()
    assert hb is not None and hb.connection_state == "connected"
    assert recovered == 0

    state["up"] = False
    await w.tick()
    await w.tick()
    hb = repo.read_heartbeat()
    assert hb is not None and hb.connection_state == "reconnecting"
    assert recovered == 0

    state["up"] = True
    await w.tick()
    await w.tick()
    hb = repo.read_heartbeat()
    assert hb is not None and hb.connection_state == "connected"
    assert recovered == 1


async def test_recovery_failure_is_retried_next_tick() -> None:
    repo = InMemoryMessageRepository()
    state = {"up": False}
    calls = 0

    async def on_recovered() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("boom")

    w = ConnectionWatcher(lambda: state["up"], HeartbeatWriter(repo, FakeClock(NOW)), on_recovered)
    await w.tick()
    state["up"] = True
    await w.tick()
    await w.tick()
    assert calls == 2
    hb = repo.read_heartbeat()
    assert hb is not None and hb.connection_state == "connected"
    await w.tick()
    assert calls == 2


async def test_heartbeat_connected_before_recovery_backfill() -> None:
    repo = InMemoryMessageRepository()
    state = {"up": False}
    seen: list[str | None] = []

    async def on_recovered() -> None:
        hb = repo.read_heartbeat()
        seen.append(hb.connection_state if hb else None)

    w = ConnectionWatcher(lambda: state["up"], HeartbeatWriter(repo, FakeClock(NOW)), on_recovered)
    await w.tick()
    state["up"] = True
    await w.tick()
    assert seen == ["connected"]


async def test_on_disconnect_called_once_per_outage() -> None:
    repo = InMemoryMessageRepository()
    state = {"up": True}
    downs = 0

    async def on_recovered() -> None:
        return None

    def on_disconnect() -> None:
        nonlocal downs
        downs += 1

    w = ConnectionWatcher(
        lambda: state["up"], HeartbeatWriter(repo, FakeClock(NOW)), on_recovered, on_disconnect
    )
    await w.tick()
    state["up"] = False
    await w.tick()
    await w.tick()
    assert downs == 1
    state["up"] = True
    await w.tick()
    state["up"] = False
    await w.tick()
    assert downs == 2


async def test_heartbeat_keeps_going_while_the_recovery_hangs() -> None:
    repo, clock = InMemoryMessageRepository(), FakeClock(NOW)
    state = {"up": False}
    downs = 0
    calls = 0
    release = asyncio.Event()

    async def on_recovered() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            state["up"] = False  # dropped again in the middle of the backfill
            await release.wait()

    def on_disconnect() -> None:
        nonlocal downs
        downs += 1

    w = ConnectionWatcher(
        lambda: state["up"], HeartbeatWriter(repo, clock), on_recovered, on_disconnect, beat_s=0.001
    )
    await w.tick()
    state["up"] = True
    tick = asyncio.create_task(w.tick())
    async with asyncio.timeout(5):
        while True:
            hb = repo.read_heartbeat()
            if calls and hb is not None and hb.connection_state == "reconnecting":
                break
            await asyncio.sleep(0.001)
        assert not tick.done()
        state["up"] = True
        release.set()
        await tick
    assert downs == 2  # new cursors for the channels already caught up
    await w.tick()
    assert calls == 2  # the second drop gets its own backfill
    await w.tick()
    assert calls == 2


async def test_cancelling_the_tick_stops_the_recovery() -> None:
    state = {"up": False}
    started, stopped = asyncio.Event(), asyncio.Event()

    async def on_recovered() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    w = ConnectionWatcher(
        lambda: state["up"],
        HeartbeatWriter(InMemoryMessageRepository(), FakeClock(NOW)),
        on_recovered,
    )
    await w.tick()
    state["up"] = True
    tick = asyncio.create_task(w.tick())
    async with asyncio.timeout(5):
        await started.wait()
        tick.cancel()
        await asyncio.gather(tick, return_exceptions=True)
        await stopped.wait()
