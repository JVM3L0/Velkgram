"""`/auth/*` and `/me`: the session endpoints of the JSON API."""

from collections.abc import Callable, Iterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response

from velkgram.accounts import User, UserCommands
from velkgram.accounts.api.schemas import LoginIn, MeOut, UserOut
from velkgram.shared.api_errors import ApiError
from velkgram.shared.db import Database

LoginOutcome = Literal["ok", "fail", "locked"]


_THEMES: dict[str, Literal["system", "dark", "light"]] = {
    "system": "system",
    "dark": "dark",
    "light": "light",
}


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id or 0,
        username=user.username,
        role=user.role.value,
        telegram_configured=user.telegram_chat_id is not None,
    )


def build_auth_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    current_user: Callable[..., User],
    make_commands: Callable[[Database], UserCommands],
    attempt_login: Callable[[Callable[[], bool], str], LoginOutcome],
    session_key: str,
    theme_of: Callable[[Request], str],
    push_available: bool,
) -> APIRouter:
    router = APIRouter()

    @router.post("/auth/login", response_model=UserOut, tags=["auth"])
    def login(
        body: LoginIn,
        request: Request,
        conn: Annotated[Database, Depends(get_conn)],
    ) -> UserOut:
        commands = make_commands(conn)
        found: list[User] = []

        def verify() -> bool:
            user = commands.authenticate(body.username, body.password)
            if user is not None and user.id is not None:
                found.append(user)
            return bool(found)

        outcome = attempt_login(verify, body.username.strip().lower()[:64])
        if outcome == "locked":
            raise ApiError(
                429, "rate_limited", "Muitas tentativas. Tente novamente em alguns minutos."
            )
        if outcome == "fail":
            raise ApiError(401, "invalid_credentials", "Usuário ou senha incorretos")
        request.session.clear()  # never keep another account's session data
        request.session[session_key] = found[0].id
        return user_out(found[0])

    @router.post("/auth/logout", status_code=204, tags=["auth"])
    def logout(request: Request) -> Response:
        request.session.clear()
        return Response(status_code=204)

    @router.get("/me", response_model=MeOut, tags=["auth"])
    def me(request: Request, user: Annotated[User, Depends(current_user)]) -> MeOut:
        return MeOut(
            user=user_out(user),
            theme=_THEMES.get(theme_of(request), "system"),
            push_available=push_available,
        )

    return router
