"""Request and response models of the account endpoints (the public contract)."""

from datetime import datetime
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


class AdminUserOut(BaseModel):
    id: int
    username: str
    role: Literal["admin", "user"]
    enabled: bool
    can_login: bool
    """False for an account that has no password yet."""
    telegram_chat_id: str | None
    created_at: datetime


class NewUserIn(BaseModel):
    username: str = Field(max_length=100)
    role: Literal["admin", "user"] = "user"


class GeneratedPasswordOut(BaseModel):
    user: AdminUserOut
    password: str
    """Shown once: only its hash is stored."""


class EnabledIn(BaseModel):
    enabled: bool


class TestResultOut(BaseModel):
    username: str
    sent: bool
    detail: str


class TestResultsOut(BaseModel):
    results: list[TestResultOut]
