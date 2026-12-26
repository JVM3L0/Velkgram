"""Connection watcher: the only writer of the heartbeat connection state."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from velkgram.ingestion.services.heartbeat import HeartbeatWriter

log = logging.getLogger(__name__)

BEAT_INTERVAL_S = 30.0


class ConnectionWatcher:
    def __init__(
        self,
        is_connected: Callable[[], bool],
        heartbeat: HeartbeatWriter,
        on_recovered: Callable[[], Awaitable[None]],
        on_disconnect: Callable[[], None] = lambda: None,
        beat_s: float = BEAT_INTERVAL_S,
    ) -> None:
        self._is_connected = is_connected
        self._heartbeat = heartbeat
        self._on_recovered = on_recovered
        self._on_disconnect = on_disconnect
        self._beat_s = beat_s
        self._was_down = False

    async def tick(self) -> None:
        if not self._is_connected():
            if not self._was_down:
                self._disconnected()
            self._was_down = True
            self._heartbeat.beat("reconnecting")
            return
        self._heartbeat.beat("connected")
        if self._was_down:
            try:
                dropped_again = await self._recover()
            except Exception:
                log.exception("recovery_backfill_failed")
            else:
                self._was_down = dropped_again

    def _disconnected(self) -> None:
        try:
            self._on_disconnect()
        except Exception:
            log.exception("disconnect_hook_failed")

    async def _recover(self) -> bool:
        """Run the recovery, beating meanwhile; True when the connection dropped again during it.

        A request made just before a new drop only returns once Telegram is back, however long.
        """
        dropped = False

        async def recover() -> None:
            await self._on_recovered()

        task = asyncio.create_task(recover())
        try:
            while not (await asyncio.wait({task}, timeout=self._beat_s))[0]:
                connected = self._is_connected()
                if not connected and not dropped:
                    dropped = True
                    self._disconnected()
                try:
                    self._heartbeat.beat("connected" if connected else "reconnecting")
                except Exception:
                    log.exception("recovery_heartbeat_failed")
            task.result()
        finally:
            task.cancel()
        return dropped
