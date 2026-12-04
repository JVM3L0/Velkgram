"""`/push/*`: Web Push key, device subscription and a test notification (JSON)."""

import re
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from velkgram.accounts import User
from velkgram.alerting.domain.models import AlertMessage
from velkgram.alerting.domain.push import PushSubscription, is_allowed_endpoint
from velkgram.alerting.ports.notifier import NotConfigured, Notifier, NotifierError
from velkgram.alerting.ports.push_subscriptions import PushSubscriptionStore
from velkgram.shared.api_errors import ApiError
from velkgram.shared.db import Database
from velkgram.shared.ports import Clock

_MAX_BODY = 8192
_BASE64URL = re.compile(r"[A-Za-z0-9_-]+={0,2}")
_INVALID = "Inscrição inválida"


class KeysIn(BaseModel):
    p256dh: str = Field(max_length=128)
    auth: str = Field(max_length=64)


class SubscribeIn(BaseModel):
    endpoint: str = Field(max_length=4096)
    keys: KeysIn


class EndpointIn(BaseModel):
    endpoint: str = Field(max_length=4096)


class KeyOut(BaseModel):
    key: str
    """The VAPID public key the browser subscribes with."""


class SubscribedOut(BaseModel):
    subscribed: bool


class PushSentOut(BaseModel):
    message: str


def _capped(request: Request) -> None:
    """A subscription is a few hundred bytes: refuse a body that declares more than the cap."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > _MAX_BODY:
        raise ApiError(413, "payload_too_large", "Corpo grande demais")


def _valid_key(value: str) -> bool:
    return bool(value) and _BASE64URL.fullmatch(value) is not None


def build_push_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    current_user: Callable[..., User],
    public_key: str,
    make_store: Callable[[Database], PushSubscriptionStore],
    make_notifier: Callable[[Database], Notifier],
    clock: Clock,
) -> APIRouter:
    router = APIRouter(tags=["push"], dependencies=[Depends(_capped)])

    @router.get("/push/key", response_model=KeyOut)
    def key(_user: Annotated[User, Depends(current_user)]) -> KeyOut:
        return KeyOut(key=public_key)

    @router.post("/push/subscribe", status_code=204)
    def subscribe(
        body: SubscribeIn,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> Response:
        if not (
            is_allowed_endpoint(body.endpoint)
            and _valid_key(body.keys.p256dh)
            and _valid_key(body.keys.auth)
        ):
            raise ApiError(400, "invalid_subscription", _INVALID)
        make_store(conn).add(
            PushSubscription(
                None, user.id or 0, body.endpoint, body.keys.p256dh, body.keys.auth, clock.now()
            )
        )
        return Response(status_code=204)

    @router.post("/push/unsubscribe", status_code=204)
    def unsubscribe(
        body: EndpointIn,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> Response:
        make_store(conn).remove(user.id or 0, body.endpoint)  # someone else's endpoint: no effect
        return Response(status_code=204)

    @router.post("/push/status", response_model=SubscribedOut)
    def status(
        body: EndpointIn,
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> SubscribedOut:
        return SubscribedOut(subscribed=make_store(conn).has_endpoint(user.id or 0, body.endpoint))

    @router.post("/push/test", response_model=PushSentOut)
    async def test_push(
        conn: Annotated[Database, Depends(get_conn)],
        user: Annotated[User, Depends(current_user)],
    ) -> PushSentOut:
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
        try:
            await make_notifier(conn).notify(message)
        except NotConfigured as exc:
            raise ApiError(
                409,
                "no_device",
                "Nenhum aparelho ativado: ative as notificações neste aparelho",
            ) from exc
        except NotifierError as exc:
            raise ApiError(502, "push_failed", "Falha ao enviar a notificação de teste") from exc
        return PushSentOut(message="Notificação de teste enviada")

    return router
