"""`/system/ingestion`: collector heartbeat, channel activity and recent failures."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends

from velkgram.accounts import User
from velkgram.ingestion import IngestionQueries
from velkgram.ingestion.api.schemas import (
    BannerOut,
    BotOut,
    ChannelActivityOut,
    CollectorOut,
    EnrichOut,
    FailureOut,
    SystemStatusOut,
)
from velkgram.ingestion.web.banner import collector_banner
from velkgram.ingestion.web.router import HEARTBEAT_STALE_AFTER
from velkgram.shared.db import Database
from velkgram.shared.ports import Clock


def build_system_router(
    *,
    get_conn: Callable[..., Iterator[Database]],
    admin_user: Callable[..., User],
    make_queries: Callable[[Database], IngestionQueries],
    channels: Callable[[Database], list[tuple[int, str, int, datetime]]],
    recent_failures: Callable[[Database], list[tuple[str, str, datetime]]],
    clock: Clock,
    enrich_status: Callable[[Database], dict[str, object] | None],
    notifier_status: Callable[[Database], dict[str, object] | None],
) -> APIRouter:
    router = APIRouter(tags=["system"], dependencies=[Depends(admin_user)])

    @router.get("/system/ingestion", response_model=SystemStatusOut)
    def status(conn: Annotated[Database, Depends(get_conn)]) -> SystemStatusOut:
        now = clock.now()
        queries = make_queries(conn)
        beat = queries.heartbeat()
        banner = collector_banner(
            beat.connection_state if beat else None,
            beat.last_seen if beat else None,
            now,
            HEARTBEAT_STALE_AFTER,
        )
        active = channels(conn)
        last = queries.last_message_at([telegram_id for telegram_id, _, _, _ in active])
        activity = []
        for telegram_id, name, silent_after_hours, created_at in active:
            last_message = last.get(telegram_id)
            activity.append(
                ChannelActivityOut(
                    name=name,
                    last_message_at=last_message,
                    silent=now - (last_message or created_at) > timedelta(hours=silent_after_hours),
                    silent_after_hours=silent_after_hours,
                )
            )
        raw = enrich_status(conn)
        last_run = raw["last_run_at"] if raw is not None else None
        bot = notifier_status(conn)
        return SystemStatusOut(
            banner=BannerOut(kind=banner.kind, title=banner.title, detail=banner.detail),
            collector=None
            if beat is None
            else CollectorOut(
                state=beat.connection_state,
                reason=beat.fatal_reason,
                last_seen_at=beat.last_seen,
                stale=now - beat.last_seen > HEARTBEAT_STALE_AFTER,
                messages_seen=beat.messages_seen,
                alerts_sent=beat.alerts_sent,
            ),
            stale_after_seconds=int(HEARTBEAT_STALE_AFTER.total_seconds()),
            channels=activity,
            failures=[FailureOut(wish=w, status=s, at=at) for w, s, at in recent_failures(conn)],
            enrich=EnrichOut(
                last_run_at=last_run if isinstance(last_run, datetime) else None,
                pending=_count(raw, "pending"),
                blocked=_count(raw, "blocked"),
            ),
            bot=None
            if bot is None
            else BotOut(status=str(bot["status"]), detail=_text(bot["detail"])),
        )

    return router


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _count(raw: dict[str, object] | None, key: str) -> int:
    value = None if raw is None else raw[key]
    return value if isinstance(value, int) else 0
