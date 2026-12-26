from unittest.mock import AsyncMock, MagicMock

import pytest

from velkgram.ingestion.adapters.telethon.client import TelethonBotClient


def _telethon() -> MagicMock:
    return MagicMock(start=AsyncMock(), send_message=AsyncMock(), disconnect=AsyncMock())


async def test_a_new_login_uses_a_new_telethon_client() -> None:
    # The old one may still hold sends that timed out; reviving it would deliver them late.
    old, new = _telethon(), _telethon()
    made = [old, new]
    bot = TelethonBotClient(lambda: made.pop(0))
    await bot.start("tok")
    await bot.disconnect()
    await bot.start("tok")
    await bot.send_message(1, "oi", link_preview=False)
    old.disconnect.assert_awaited_once()
    old.send_message.assert_not_called()
    new.send_message.assert_awaited_once()


async def test_sending_without_a_login_is_a_connection_error() -> None:
    bot = TelethonBotClient(_telethon)
    await bot.disconnect()  # nothing to close
    with pytest.raises(ConnectionError):
        await bot.send_message(1, "oi", link_preview=False)
