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


class MeOut(BaseModel):
    user: UserOut
    theme: Literal["system", "dark", "light"]
    push_available: bool
