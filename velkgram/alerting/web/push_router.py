"""Web Push routes: the public key, device subscribe/unsubscribe/status and a test push."""

import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from velkgram.accounts import User
from velkgram.alerting.domain.models import AlertMessage
from velkgram.alerting.domain.push import PushSubscription, is_allowed_endpoint
from velkgram.alerting.ports.notifier import NotConfigured, Notifier, NotifierError
from velkgram.alerting.ports.push_subscriptions import PushSubscriptionStore
from velkgram.shared.ports import Clock

_MAX_BODY = 8192
_BASE64URL = re.compile(r"[A-Za-z0-9_-]+={0,2}")
_MAX_P256DH = 128
_MAX_AUTH = 64


def _invalid() -> Response:
    return JSONResponse({"error": "Inscrição inválida"}, status_code=400)


async def _read_capped(request: Request) -> bytes | None:
    """The body, or None as soon as it is known to exceed the cap (nothing more is read)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > _MAX_BODY:
        return None
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > _MAX_BODY:
            return None
    return bytes(body)


async def _json_object(request: Request) -> dict[str, Any] | None:
    body = await _read_capped(request)
    if body is None:
        return None
    try:
        data = json.loads(body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _key(value: object, limit: int) -> str | None:
    ok = isinstance(value, str) and 0 < len(value) <= limit and _BASE64URL.fullmatch(value)
    return value if ok and isinstance(value, str) else None


def _endpoint(data: dict[str, Any] | None) -> str | None:
    value = None if data is None else data.get("endpoint")
    return value if isinstance(value, str) and value else None


def build_push_router(
    *,
    get_conn: Callable[..., Iterator[sqlite3.Connection]],
    current_user: Callable[..., User],
    public_key: str,
    make_store: Callable[[sqlite3.Connection], PushSubscriptionStore],
    make_notifier: Callable[[sqlite3.Connection], Notifier],
    clock: Clock,
) -> APIRouter:
    router = APIRouter()

    @router.get("/key")
    def key() -> Response:
        return JSONResponse({"key": public_key})

    @router.post("/subscribe")
    async def subscribe(
        request: Request,
        conn: Annotated[sqlite3.Connection, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> Response:
        data = await _json_object(request)
        endpoint = _endpoint(data)
        keys = None if data is None else data.get("keys")
        if endpoint is None or not is_allowed_endpoint(endpoint) or not isinstance(keys, dict):
            return _invalid()
        p256dh = _key(keys.get("p256dh"), _MAX_P256DH)
        auth = _key(keys.get("auth"), _MAX_AUTH)
        if p256dh is None or auth is None:
            return _invalid()
        make_store(conn).add(
            PushSubscription(None, user.id or 0, endpoint, p256dh, auth, clock.now())
        )
        return Response(status_code=204)

    @router.post("/unsubscribe")
    async def unsubscribe(
        request: Request,
        conn: Annotated[sqlite3.Connection, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> Response:
        endpoint = _endpoint(await _json_object(request))
        if endpoint is None:
            return _invalid()
        make_store(conn).remove(user.id or 0, endpoint)  # someone else's endpoint: no effect
        return Response(status_code=204)

    @router.post("/status")
    async def status(
        request: Request,
        conn: Annotated[sqlite3.Connection, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> Response:
        endpoint = _endpoint(await _json_object(request))
        if endpoint is None:
            return _invalid()
        return JSONResponse({"subscribed": make_store(conn).has_endpoint(user.id or 0, endpoint)})

    @router.post("/teste")
    async def test_push(
        conn: Annotated[sqlite3.Connection, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> Response:
        message = AlertMessage(
            wish_name="Velkgram",
            text="Notificação de teste",
            price_cents=None,
            channel_name="Velkgram",
            link=None,
            delayed_minutes=None,
            title="As notificações estão funcionando neste aparelho",
            user_id=user.id or 0,
        )
        failure: tuple[int, str] | None = None
        try:
            await make_notifier(conn).notify(message)
        except NotConfigured:
            failure = (409, "Nenhum aparelho ativado: ative as notificações neste aparelho")
        except NotifierError:
            failure = (502, "Falha ao enviar a notificação de teste")
        if failure is not None:
            return JSONResponse({"message": failure[1]}, status_code=failure[0])
        return JSONResponse({"message": "Notificação de teste enviada"})

    return router
