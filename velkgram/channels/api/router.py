"""`/channels`: the administrator's list of monitored Telegram channels."""

from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from velkgram.accounts import User
from velkgram.channels import Channel, ChannelCommands, ChannelRepository, InvalidChannel
from velkgram.channels.api.schemas import ChannelOut, EnabledIn, NewChannelIn
from velkgram.shared.api_errors import ApiError
from velkgram.shared.api_ids import parse_id
from velkgram.shared.db import Database
from velkgram.shared.ports import Clock

_NOT_FOUND = "Canal não encontrado"


def build_channels_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    admin_user: Callable[..., User],
    make_repo: Callable[[Database], ChannelRepository],
    clock: Clock,
    last_messages: Callable[[Database, Sequence[int]], Mapping[int, datetime]],
) -> APIRouter:
    router = APIRouter(tags=["channels"], dependencies=[Depends(admin_user)])

    def out(conn: Database, channels: Sequence[Channel]) -> list[ChannelOut]:
        ids = [c.telegram_id for c in channels if c.telegram_id is not None]
        last = last_messages(conn, ids) if ids else {}
        return [
            ChannelOut(
                id=c.id or 0,
                ref=c.ref,
                telegram_id=None if c.telegram_id is None else str(c.telegram_id),
                name=c.name,
                status=c.status.value,
                error=c.error,
                enabled=c.enabled,
                silent_after_hours=c.silent_after_hours,
                last_message_at=last.get(c.telegram_id) if c.telegram_id is not None else None,
                created_at=c.created_at,
            )
            for c in channels
        ]

    def existing(repo: ChannelRepository, raw_id: str) -> Channel:
        channel_id = parse_id(raw_id)
        channel = repo.get(channel_id) if channel_id is not None else None
        if channel is None:
            raise ApiError(404, "not_found", _NOT_FOUND)
        return channel

    @router.get("/channels", response_model=list[ChannelOut])
    def list_channels(conn: Annotated[Database, Depends(get_conn)]) -> list[ChannelOut]:
        return out(conn, make_repo(conn).list_all())

    @router.post("/channels", response_model=ChannelOut, status_code=201)
    def add(body: NewChannelIn, conn: Annotated[Database, Depends(get_conn)]) -> ChannelOut:
        try:
            channel = ChannelCommands(make_repo(conn), clock).add(body.ref)
        except InvalidChannel as exc:
            raise ApiError(400, "invalid_channel", exc.message_pt, {"ref": exc.message_pt}) from exc
        return out(conn, [channel])[0]

    @router.put("/channels/{channel_id}/enabled", response_model=ChannelOut)
    def set_enabled(
        channel_id: str, body: EnabledIn, conn: Annotated[Database, Depends(get_conn)]
    ) -> ChannelOut:
        repo = make_repo(conn)
        channel = existing(repo, channel_id)
        ChannelCommands(repo, clock).toggle(channel.id or 0, body.enabled)
        return out(conn, [existing(repo, channel_id)])[0]

    @router.delete("/channels/{channel_id}", status_code=204)
    def delete(channel_id: str, conn: Annotated[Database, Depends(get_conn)]) -> Response:
        repo = make_repo(conn)
        channel = existing(repo, channel_id)
        ChannelCommands(repo, clock).remove(channel.id or 0)
        return Response(status_code=204)

    return router
