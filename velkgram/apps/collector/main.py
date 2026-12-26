"""Collector runtime: background loops and the process entry point (spec §6.1, §6.5, §7)."""

import asyncio
import logging
import os
import signal
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

from telethon import TelegramClient

from velkgram.alerting import Notifier
from velkgram.alerting.adapters.accounts_api import AccountsActiveUsers, AccountsChatDirectory
from velkgram.alerting.adapters.notify_log import LogNotifier
from velkgram.alerting.adapters.notify_telegram import BotClient, TelegramBotNotifier
from velkgram.alerting.adapters.notify_webpush import WebPushNotifier
from velkgram.alerting.adapters.push_pywebpush import PyWebPushSender
from velkgram.alerting.ports.notifier_state import NotifierStateStore, NotifierStatus
from velkgram.alerting.ports.push_sender import PushSender
from velkgram.alerting.services.fanout import FanOutNotifier
from velkgram.alerting.services.routing import UserRoutedNotifier
from velkgram.apps.collector.collector import Collector
from velkgram.apps.enrichment import EnricherHost
from velkgram.apps.notifier_wiring import ChatHolder, make_bot_client
from velkgram.apps.storage import (
    change_signal,
    migrate,
    notifier_state,
    open_database,
    push_subscriptions,
    user_repo,
)
from velkgram.ingestion.adapters.telethon.client import (
    build_client,
    is_auth_fatal,
)
from velkgram.ingestion.adapters.telethon.gateway import TelethonGateway
from velkgram.ingestion.adapters.telethon.listener import register_handlers
from velkgram.shared.adapters.bus_memory import MemoryBus
from velkgram.shared.adapters.clock_system import SystemClock
from velkgram.shared.config import Settings, load_settings
from velkgram.shared.db import Database
from velkgram.shared.events import ChannelsChanged, WishlistChanged
from velkgram.shared.logging import configure_logging
from velkgram.shared.ports import ChangeSignal, Clock

log = logging.getLogger(__name__)

SIGNAL_INTERVAL_S = 3.0
GAP_CHECK_INTERVAL_S = 600.0
RETRY_INTERVAL_S = 60.0
HOUSEKEEPING_INTERVAL_S = 30.0
GET_ME_TIMEOUT_S = 5.0
PUSH_TIMEOUT_S = 5.0  # a dead device must leave time for the Telegram fallback
PUSH_HTTP_MARGIN_S = 1.0  # the HTTP call gives up this much before the notifier does

Sleep = Callable[[float], Awaitable[None]]


async def _loop(
    collector: Collector,
    sleep: Sleep,
    interval: float,
    entry: Callable[[], Awaitable[None]],
    name: str,
) -> None:
    while not collector.stopped:
        await sleep(interval)
        if collector.stopped:
            return
        try:
            await entry()
        except Exception:
            log.exception("loop_failed", extra={"loop": name})


def run_loops(
    collector: Collector, signal: ChangeSignal, sleep: Sleep = asyncio.sleep
) -> list[asyncio.Task[None]]:
    """Start the background loops. The first task is the bus dispatcher (runs until cancelled)."""

    async def poll_signal() -> None:
        changed = await signal.changed()
        if "wishlist" in changed:
            await collector.bus.publish(WishlistChanged(changed["wishlist"]))
        if "channels" in changed:
            await collector.bus.publish(ChannelsChanged(changed["channels"]))

    specs: list[tuple[str, float, Callable[[], Awaitable[None]]]] = [
        ("signal", SIGNAL_INTERVAL_S, poll_signal),
        ("gap_check", GAP_CHECK_INTERVAL_S, collector.run_gap_check),
        ("retry_failed", RETRY_INTERVAL_S, collector.run_retry_failed),
        ("housekeeping", HOUSEKEEPING_INTERVAL_S, collector.housekeeping_tick),
    ]
    bus_coro: Coroutine[Any, Any, None] = collector.bus.run()  # type: ignore[assignment]
    bus_task = asyncio.create_task(bus_coro, name="event_bus")
    bus_task.add_done_callback(_log_bus_stopped)
    tasks = [bus_task]
    tasks += [
        asyncio.create_task(_loop(collector, sleep, interval, entry, name), name=name)
        for name, interval, entry in specs
    ]
    return tasks


def _log_bus_stopped(task: asyncio.Task[None]) -> None:
    if task.cancelled():
        return
    log.error("event_bus_stopped", exc_info=task.exception())


async def _idle_forever() -> None:
    await asyncio.Event().wait()


async def _beat_while_starting(collector: Collector, gateway: TelethonGateway) -> None:
    """Startup waits out a Telegram outage, so the status page must see a live collector."""
    while True:
        try:
            collector.heartbeat.beat("connected" if gateway.is_connected() else "reconnecting")
        except Exception:
            log.exception("startup_heartbeat_failed")
        await asyncio.sleep(HOUSEKEEPING_INTERVAL_S)


async def _notify_start_failure(notifier: Notifier, exc: Exception) -> None:
    try:
        await notifier.notify_system(f"Velkgram: o coletor falhou ao iniciar: {type(exc).__name__}")
    except Exception:
        log.exception("start_failure_notify_failed")


def build_notifier(
    settings: Settings,
    conn: Database,
    clock: Clock,
    bot_client: BotClient | None = None,
    push_sender: PushSender | None = None,
) -> tuple[Notifier, TelegramBotNotifier | None, ChatHolder | None]:
    notifier, bot, holder = _build_primary_notifier(settings, conn, clock, bot_client)
    if settings.push_enabled:
        sender = push_sender or PyWebPushSender(
            settings.vapid_private_key or "",
            settings.vapid_subject or "",
            timeout_s=PUSH_TIMEOUT_S - PUSH_HTTP_MARGIN_S,
        )
        push = WebPushNotifier(
            sender,
            push_subscriptions(conn),
            AccountsActiveUsers(user_repo(conn)),
            timeout_s=PUSH_TIMEOUT_S,
        )
        # Push first; users without a device (or whose pushes fail) keep getting Telegram.
        notifier = FanOutNotifier(notifier, push)
    return notifier, bot, holder


def _build_primary_notifier(
    settings: Settings,
    conn: Database,
    clock: Clock,
    bot_client: BotClient | None,
) -> tuple[Notifier, TelegramBotNotifier | None, ChatHolder | None]:
    state = notifier_state(conn)
    if settings.notifier != "telegram":
        state.set(NotifierStatus.DISABLED, None, clock.now())
        return LogNotifier(), None, None
    token = settings.alert_bot_token
    if token is None:
        raise ValueError("ALERT_BOT_TOKEN is required when NOTIFIER=telegram")
    if state.get() is None:
        state.set(NotifierStatus.ERROR, "iniciando", clock.now())  # set_chat_id needs a row
    holder = ChatHolder(settings.alert_chat_id)
    bot = TelegramBotNotifier(
        bot_client or make_bot_client(settings),
        token,
        chat_id=lambda: holder.resolve(state),
        state=state,
        clock=clock,
    )
    directory = AccountsChatDirectory(user_repo(conn), admin_fallback=lambda: holder.resolve(state))
    # Each alert goes to the chat of its user; system messages stay on the bot's own chat.
    return UserRoutedNotifier(bot, directory), bot, holder


async def remember_chat(
    client: TelegramClient, holder: ChatHolder, state: NotifierStateStore
) -> None:
    if holder.override is not None:
        return
    try:
        async with asyncio.timeout(GET_ME_TIMEOUT_S):
            me = await client.get_me()  # type: ignore[misc]
    except Exception as exc:
        log.warning("get_me_failed", extra={"error": type(exc).__name__})
        return
    chat_id = getattr(me, "id", None)
    if not isinstance(chat_id, int):
        log.warning("get_me_failed", extra={"error": "no_user"})
        return
    holder.current = chat_id
    state.set_chat_id(chat_id)


async def run(
    settings: Settings,
    client: TelegramClient,
    notifier: Notifier | None = None,
    sleep: Sleep = asyncio.sleep,
    *,
    bot_client: BotClient | None = None,
    enricher: EnricherHost | None = None,
) -> None:
    clock = SystemClock()
    conn = open_database(settings)
    migrate(conn)  # fatal() writes a heartbeat row
    gateway = TelethonGateway(client, clock)
    bot: TelegramBotNotifier | None = None
    holder: ChatHolder | None = None
    if notifier is None:
        notifier_, bot, holder = build_notifier(settings, conn, clock, bot_client)
    else:
        notifier_ = notifier
    collector = Collector(
        conn,
        gateway,
        notifier_,
        clock,
        MemoryBus(),
        sleep,
        retention_days=settings.retention_days,
        app_timezone=settings.app_timezone,
        on_offer_created=enricher.wake if enricher is not None else None,
    )
    if enricher is not None:
        enricher.start()
    try:
        tasks: list[asyncio.Task[None]] = []
        starting = asyncio.create_task(_beat_while_starting(collector, gateway))
        try:
            if bot is not None:
                bot.begin_login()  # background; never blocks the user client's startup
            await client.connect()  # type: ignore[misc]
            await client.catch_up()  # type: ignore[misc]
            if not await client.is_user_authorized():
                starting.cancel()  # before `fatal`, whose heartbeat must be the last one
                await collector.fatal("session not authorized")
            else:
                if holder is not None:
                    await remember_chat(client, holder, notifier_state(conn))
                await gateway.warm_entity_cache()
                register_handlers(client, collector.ingestor, clock)
                # Baseline before start(): web changes made during startup are still published.
                signal = change_signal(conn)
                try:
                    await collector.start()
                except Exception as exc:
                    if not is_auth_fatal(exc):
                        await _notify_start_failure(notifier_, exc)
                    raise
                starting.cancel()  # the housekeeping loop beats from here on
                tasks = run_loops(collector, signal, sleep)
                await client.run_until_disconnected()  # type: ignore[misc]
                # Only an invalid session idles below; any other end must restart the process.
                raise ConnectionError("telegram client disconnected")
        except Exception as exc:
            starting.cancel()
            if not is_auth_fatal(exc):
                log.exception("collector_crashed")
                raise
            log.error("auth_fatal", extra={"reason": str(exc)})
            await collector.fatal(str(exc))
        finally:
            starting.cancel()
            for t in tasks:
                t.cancel()
            try:
                await collector.stop_offer_worker()  # also the coupon alerter
            finally:
                if bot is not None:
                    await bot.aclose()
        await _idle_forever()
    finally:
        if enricher is not None:
            await asyncio.to_thread(enricher.stop)  # joins the workers: off the event loop


async def main() -> None:
    settings = load_settings(os.environ)
    configure_logging(settings.log_level)
    # SIGTERM cancels `run`, so its cleanup runs: the enricher stops between URLs, the bot closes.
    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    terminated = False

    def on_sigterm() -> None:
        nonlocal terminated
        terminated = True
        if task is not None:
            task.cancel()

    loop.add_signal_handler(signal.SIGTERM, on_sigterm)
    try:
        await run(
            settings,
            build_client(settings, keep_reconnecting=True),
            enricher=EnricherHost(settings),
        )
    except asyncio.CancelledError:
        if not terminated:
            raise
    finally:
        loop.remove_signal_handler(signal.SIGTERM)
