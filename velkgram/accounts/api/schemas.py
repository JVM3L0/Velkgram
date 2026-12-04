"""Request and response models of the account endpoints (the public contract)."""

from typing import Literal

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=1000)


class UserOut(BaseModel):
    id: int
    username: str
    role: Literal["admin", "user"]
    telegram_configured: bool
    telegram_chat_id: str | None
    """A string: Telegram ids are 64-bit."""


class MeOut(BaseModel):
    user: UserOut
    theme: Literal["system", "dark", "light"]
    push_available: bool


class TelegramIn(BaseModel):
    chat_id: str | None = Field(max_length=40)
    """Digits, or null/empty to clear it."""


class PasswordIn(BaseModel):
    current: str = Field(max_length=1000)
    new: str = Field(max_length=1000)


class ThemeIn(BaseModel):
    mode: Literal["system", "dark", "light"]


class SentOut(BaseModel):
    sent: bool
