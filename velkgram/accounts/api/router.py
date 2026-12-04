"""`/auth/*` and `/me`: the session endpoints of the JSON API."""

from collections.abc import Awaitable, Callable, Iterator
from dataclasses import replace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response

from velkgram.accounts import User, UserCommands
from velkgram.accounts.api.schemas import (
    LoginIn,
    MeOut,
    PasswordIn,
    SentOut,
    TelegramIn,
    ThemeIn,
    UserOut,
)
from velkgram.accounts.domain.models import InvalidUser
from velkgram.accounts.services.telegram_chat import (
    BAD_CHAT,
    INVALID,
    describe_test_failure,
    parse_chat_id,
)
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
        telegram_chat_id=None if user.telegram_chat_id is None else str(user.telegram_chat_id),
    )


def build_auth_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    current_user: Callable[..., User],
    make_commands: Callable[[Database], UserCommands],
    attempt_login: Callable[[Callable[[], bool], str], LoginOutcome],
    start_session: Callable[[Request, User], None],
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
        start_session(request, found[0])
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


def build_profile_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    current_user: Callable[..., User],
    make_commands: Callable[[Database], UserCommands],
    send_test: Callable[[int], Awaitable[str | None]],
    start_session: Callable[[Request, User], None],
    apply_theme: Callable[[Response, str], None],
) -> APIRouter:
    """`PUT /me/telegram|password|theme` and `POST /me/telegram/test`: the user's own settings."""
    router = APIRouter(tags=["me"])

    @router.put("/me/telegram", response_model=UserOut)
    def save_chat(
        body: TelegramIn,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> UserOut:
        chat = parse_chat_id(body.chat_id or "")
        if chat is INVALID:
            raise ApiError(400, "invalid_chat_id", BAD_CHAT, {"chat_id": BAD_CHAT})
        assert chat is None or isinstance(chat, int)
        make_commands(conn).set_chat_id(user.id or 0, chat)
        return user_out(replace(user, telegram_chat_id=chat))

    @router.put("/me/password", status_code=204)
    def change_password(
        body: PasswordIn,
        request: Request,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> Response:
        commands = make_commands(conn)
        if commands.authenticate(user.username, body.current) is None:
            message = "Senha atual incorreta"
            raise ApiError(400, "wrong_password", message, {"current": message})
        try:
            commands.set_password(user.id or 0, body.new)
        except InvalidUser as exc:
            raise ApiError(
                400, "invalid_password", exc.message_pt, {"new": exc.message_pt}
            ) from exc
        renewed = commands.authenticate(user.username, body.new)
        if renewed is not None:
            start_session(request, renewed)  # this session survives; every other one ends
        return Response(status_code=204)

    @router.post("/me/telegram/test", response_model=SentOut)
    async def test_alert(user: Annotated[User, Depends(current_user)]) -> SentOut:
        if user.telegram_chat_id is None:
            raise ApiError(400, "invalid_chat_id", BAD_CHAT, {"chat_id": BAD_CHAT})
        failure = await send_test(user.telegram_chat_id)
        if failure is not None:
            raise ApiError(502, "telegram_failed", describe_test_failure(failure))
        return SentOut(sent=True)

    @router.put("/me/theme", status_code=204)
    def set_theme(body: ThemeIn, _user: Annotated[User, Depends(current_user)]) -> Response:
        response = Response(status_code=204)
        apply_theme(response, body.mode)
        return response

    return router
