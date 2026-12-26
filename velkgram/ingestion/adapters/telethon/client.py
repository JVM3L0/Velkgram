"""Telethon client factory and auth-failure classification."""

from collections.abc import Callable

from telethon import TelegramClient, errors
from telethon.sessions import StringSession

from velkgram.shared.config import Settings

_AUTH_FATAL = (
    errors.AuthKeyDuplicatedError,
    errors.AuthKeyUnregisteredError,
    errors.UserDeactivatedBanError,
    errors.SessionRevokedError,
)


_RECONNECT_DELAY_S = 5


def build_client(settings: Settings, *, keep_reconnecting: bool = False) -> TelegramClient:
    """Build an unconnected client. After `connect()` the caller awaits `client.catch_up()`.

    A StringSession keeps no update state across restarts, so backfill is the real recovery path.
    `keep_reconnecting` is for the collector: it waits out a Telegram outage of any length, since
    exiting would take the web down with it and use up the platform's restarts.
    """
    if settings.tg_api_id is None or settings.tg_api_hash is None:
        raise ValueError("TG_API_ID and TG_API_HASH are required")
    return TelegramClient(
        StringSession(settings.tg_session or ""),
        settings.tg_api_id,
        settings.tg_api_hash,
        flood_sleep_threshold=60,
        connection_retries=None if keep_reconnecting else 5,  # type: ignore[arg-type]
        retry_delay=_RECONNECT_DELAY_S if keep_reconnecting else 1,
    )


def is_auth_fatal(exc: BaseException) -> bool:
    return isinstance(exc, _AUTH_FATAL)


class TelethonBotClient:
    """Bot-token session. Satisfies alerting's `BotClient` structurally (no alerting import)."""

    def __init__(self, make_client: Callable[[], TelegramClient]) -> None:
        self._make_client = make_client
        self._client: TelegramClient | None = None

    async def start(self, bot_token: str) -> None:
        # A new client per login: Telethon keeps timed-out sends queued across a reconnect, so
        # reviving the old one would deliver alerts that were retried since.
        if self._client is None:
            self._client = self._make_client()
        await self._client.start(bot_token=bot_token)  # type: ignore[misc]

    async def send_message(
        self, chat_id: int, text: str, *, link_preview: bool, html: bool = False
    ) -> None:
        if self._client is None:
            raise ConnectionError("bot not started")
        await self._client.send_message(  # type: ignore[misc]
            chat_id, text, link_preview=link_preview, parse_mode="html" if html else None
        )

    async def disconnect(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.disconnect()  # type: ignore[misc]


def build_bot_client(settings: Settings) -> TelethonBotClient:
    """A separate in-memory session for the alert bot; never touches the user session."""
    if settings.tg_api_id is None or settings.tg_api_hash is None:
        raise ValueError("TG_API_ID and TG_API_HASH are required")
    api_id, api_hash = settings.tg_api_id, settings.tg_api_hash
    return TelethonBotClient(
        lambda: TelegramClient(StringSession(""), api_id, api_hash, flood_sleep_threshold=0)
    )
