"""`/users`: the administrator's account management."""

import secrets
from collections.abc import Awaitable, Callable, Iterator, Sequence
from typing import Annotated

from fastapi import APIRouter, Depends

from velkgram.accounts.api.schemas import (
    AdminUserOut,
    EnabledIn,
    GeneratedPasswordOut,
    NewUserIn,
    TelegramIn,
    TestResultOut,
    TestResultsOut,
)
from velkgram.accounts.domain.models import InvalidUser, Role, User, validate_password
from velkgram.accounts.ports.repository import UserRepository
from velkgram.accounts.services.commands import UserCommands
from velkgram.accounts.services.telegram_chat import (
    BAD_CHAT,
    INVALID,
    describe_test_failure,
    parse_chat_id,
)
from velkgram.shared.api_errors import ApiError
from velkgram.shared.api_ids import parse_id
from velkgram.shared.db import Database

_NOT_FOUND = "Usuário não encontrado"


def admin_user_out(u: User) -> AdminUserOut:
    return AdminUserOut(
        id=u.id or 0,
        username=u.username,
        role=u.role.value,
        enabled=u.enabled,
        can_login=bool(u.password_hash),
        telegram_chat_id=None if u.telegram_chat_id is None else str(u.telegram_chat_id),
        created_at=u.created_at,
    )


def build_users_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    admin_user: Callable[..., User],
    make_commands: Callable[[Database], UserCommands],
    make_repo: Callable[[Database], UserRepository],
    send_test_many: Callable[[Sequence[int]], Awaitable[dict[int, str | None]]],
) -> APIRouter:
    router = APIRouter(tags=["users"], dependencies=[Depends(admin_user)])

    def existing(repo: UserRepository, raw_id: str) -> User:
        user_id = parse_id(raw_id)
        user = repo.get(user_id) if user_id is not None else None
        if user is None:
            raise ApiError(404, "not_found", _NOT_FOUND)
        return user

    @router.get("/users", response_model=list[AdminUserOut])
    def list_users(conn: Annotated[Database, Depends(get_conn)]) -> list[AdminUserOut]:
        return [admin_user_out(u) for u in make_repo(conn).list_all()]

    @router.post("/users", response_model=GeneratedPasswordOut, status_code=201)
    def create(
        body: NewUserIn, conn: Annotated[Database, Depends(get_conn)]
    ) -> GeneratedPasswordOut:
        password = secrets.token_urlsafe(9)  # shown once; only its hash is stored
        try:
            created = make_commands(conn).create(body.username, password, Role(body.role))
        except InvalidUser as exc:
            raise ApiError(
                400, "invalid_user", exc.message_pt, {"username": exc.message_pt}
            ) from exc
        return GeneratedPasswordOut(user=admin_user_out(created), password=password)

    @router.post("/users/test", response_model=TestResultsOut)
    async def broadcast_test(conn: Annotated[Database, Depends(get_conn)]) -> TestResultsOut:
        """A test alert to every enabled user that has a Telegram id; say who was left out."""
        active = [u for u in make_repo(conn).list_all() if u.enabled]
        chats = [u.telegram_chat_id for u in active if u.telegram_chat_id is not None]
        if not chats:
            raise ApiError(
                400, "no_telegram_ids", "Nenhum usuário ativo tem o id do Telegram salvo"
            )
        outcome = await send_test_many(chats)
        rows: list[TestResultOut] = []
        for u in active:
            if u.telegram_chat_id is None:
                rows.append(
                    TestResultOut(username=u.username, sent=False, detail="sem id do Telegram")
                )
                continue
            failure = outcome.get(u.telegram_chat_id, "sem resposta")
            rows.append(
                TestResultOut(username=u.username, sent=True, detail="enviado")
                if failure is None
                else TestResultOut(
                    username=u.username, sent=False, detail=describe_test_failure(failure)
                )
            )
        return TestResultsOut(results=rows)

    @router.post("/users/{user_id}/password-reset", response_model=GeneratedPasswordOut)
    def reset_password(
        user_id: str, conn: Annotated[Database, Depends(get_conn)]
    ) -> GeneratedPasswordOut:
        user = existing(make_repo(conn), user_id)
        password = secrets.token_urlsafe(9)
        validate_password(password)
        make_commands(conn).set_password(user.id or 0, password)
        return GeneratedPasswordOut(user=admin_user_out(user), password=password)

    @router.put("/users/{user_id}/enabled", response_model=AdminUserOut)
    def set_enabled(
        user_id: str, body: EnabledIn, conn: Annotated[Database, Depends(get_conn)]
    ) -> AdminUserOut:
        repo = make_repo(conn)
        user = existing(repo, user_id)
        try:
            make_commands(conn).set_enabled(user.id or 0, body.enabled)
        except InvalidUser as exc:
            raise ApiError(400, "invalid_user", exc.message_pt) from exc
        return admin_user_out(existing(repo, user_id))

    @router.put("/users/{user_id}/telegram", response_model=AdminUserOut)
    def set_chat(
        user_id: str, body: TelegramIn, conn: Annotated[Database, Depends(get_conn)]
    ) -> AdminUserOut:
        repo = make_repo(conn)
        user = existing(repo, user_id)
        chat = parse_chat_id(body.chat_id or "")
        if chat is INVALID:
            raise ApiError(400, "invalid_chat_id", BAD_CHAT, {"chat_id": BAD_CHAT})
        assert chat is None or isinstance(chat, int)
        make_commands(conn).set_chat_id(user.id or 0, chat)
        return admin_user_out(existing(repo, user_id))

    return router
