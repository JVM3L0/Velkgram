"""Web app factory: `uvicorn --factory velkgram.apps.web.main:create_app`."""

import hashlib
import logging
import os
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import ChoiceLoader, Environment, FileSystemLoader
from starlette.middleware.sessions import SessionMiddleware

import velkgram.accounts.web as accounts_web
import velkgram.alerting.web as alerting_web
import velkgram.channels.web as channels_web
import velkgram.ingestion.web as ingestion_web
import velkgram.offers.web as offers_web
import velkgram.wishlist.web as wishlist_web
from velkgram.accounts import User, UserCommands, ensure_admin
from velkgram.accounts.api.router import build_auth_router
from velkgram.accounts.api.router import build_profile_router as build_profile_api_router
from velkgram.accounts.api.users import build_users_router as build_users_api_router
from velkgram.accounts.web.router import build_profile_router, build_users_router
from velkgram.alerting.adapters.accounts_api import AccountsActiveUsers
from velkgram.alerting.adapters.notify_webpush import WebPushNotifier
from velkgram.alerting.adapters.push_pywebpush import PyWebPushSender
from velkgram.alerting.api.push import build_push_router as build_push_api_router
from velkgram.alerting.api.router import build_alerts_router as build_alerts_api_router
from velkgram.alerting.ports.push_sender import PushSender
from velkgram.alerting.web.push_router import build_push_router
from velkgram.alerting.web.router import build_router as build_alerts_router
from velkgram.apps.storage import (
    alert_queries,
    bump_state_version,
    channel_repo,
    close_database,
    ingestion_queries,
    is_storage_unavailable,
    link_repo,
    notifier_state,
    offer_queries,
    offer_repo,
    open_database,
    post_image_repo,
    push_subscriptions,
    user_repo,
    wish_repo,
)
from velkgram.apps.web.api import build_api_router
from velkgram.apps.web.api_support import (
    ApiBodyLimit,
    install_api_errors,
    require_api_admin,
    require_api_user,
)
from velkgram.apps.web.auth import hash_password, verify_password
from velkgram.apps.web.deps import get_conn, require_admin, require_user, start_session
from velkgram.apps.web.nav import nav_items
from velkgram.apps.web.spa import mount_spa
from velkgram.apps.web.telegram_test import TelegramTester, Tester
from velkgram.apps.web.theme import (
    THEME_COOKIE,
    THEME_MAX_AGE,
    THEME_MODES,
    safe_next,
    theme_classes,
)
from velkgram.apps.web.throttle import LoginThrottle
from velkgram.channels.api.router import build_channels_router as build_channels_api_router
from velkgram.channels.web.router import build_router as build_channels_router
from velkgram.ingestion.api.router import build_system_router
from velkgram.ingestion.web.router import build_router as build_status_router
from velkgram.offers import sparkline_svg
from velkgram.offers.adapters.fs.image_store import FsImageStore
from velkgram.offers.api.router import build_offers_router as build_offers_api_router
from velkgram.offers.api.wish_history import build_wish_history_router
from velkgram.offers.web.format import linkify
from velkgram.offers.web.router import WishInfo
from velkgram.offers.web.router import build_router as build_offers_router
from velkgram.shared.adapters.clock_system import SystemClock
from velkgram.shared.config import Settings, load_settings
from velkgram.shared.db import Database, make_engine
from velkgram.shared.ports import Clock
from velkgram.wishlist.api.router import WishStats
from velkgram.wishlist.api.router import build_wishes_router as build_wishes_api_router
from velkgram.wishlist.web.router import build_router as build_wishlist_router
from velkgram.wishlist.web.view import WishCardStats, format_brl, is_below_alert

_APP_TEMPLATES = Path(__file__).parent / "templates"
_STATIC_DIR = Path(__file__).parent / "static"
_MODULE_TEMPLATE_DIRS = (
    Path(wishlist_web.__file__).parent / "templates",
    Path(channels_web.__file__).parent / "templates",
    Path(accounts_web.__file__).parent / "templates",
    Path(alerting_web.__file__).parent / "templates",
    Path(ingestion_web.__file__).parent / "templates",
    Path(offers_web.__file__).parent / "templates",
)

log = logging.getLogger(__name__)

_RECENT_FAILURES = 10


def _build_templates(tz: ZoneInfo) -> Jinja2Templates:
    loaders = [FileSystemLoader(d) for d in (_APP_TEMPLATES, *_MODULE_TEMPLATE_DIRS)]
    env = Environment(loader=ChoiceLoader(loaders), autoescape=True)
    env.globals["theme_classes"] = theme_classes
    env.globals["nav_items"] = nav_items
    env.globals["theme_modes"] = THEME_MODES
    # Content hash in the URL: a new stylesheet is never served from a stale browser cache.
    env.globals["css_version"] = hashlib.sha256(
        (_STATIC_DIR / "velkgram.css").read_bytes()
    ).hexdigest()[:12]
    env.globals["js_version"] = hashlib.sha256(
        (_STATIC_DIR / "velkgram.js").read_bytes()
    ).hexdigest()[:12]
    env.globals["push_js_version"] = hashlib.sha256(
        (_STATIC_DIR / "push.js").read_bytes()
    ).hexdigest()[:12]
    env.globals["push_enabled"] = False  # create_app turns it on when the VAPID keys are set
    env.filters["brl"] = format_brl
    # Stored times are UTC; the interface shows the app timezone (America/Sao_Paulo, -3 h).
    env.filters["local"] = lambda value: value.astimezone(tz)
    env.filters["linkify"] = linkify
    env.globals["below_alert"] = is_below_alert
    return Jinja2Templates(env=env)


def _wish_names(conn: Database) -> dict[int, str]:
    return {w.id: w.name for w in wish_repo(conn).list_all() if w.id is not None}


def _user_wish_ids(conn: Database, user_id: int) -> list[int]:
    return [w.id for w in wish_repo(conn).list_for_user(user_id) if w.id is not None]


def _channel_names(conn: Database) -> dict[int, str]:
    return {
        c.telegram_id: c.name or c.ref
        for c in channel_repo(conn).list_all()
        if c.telegram_id is not None
    }


def _wish_info(conn: Database, wish_id: int) -> WishInfo | None:
    w = wish_repo(conn).get(wish_id)
    if w is None or w.id is None:
        return None
    return WishInfo(
        id=w.id,
        name=w.name,
        required_terms=w.required_terms,
        excluded_terms=w.excluded_terms,
        max_price_cents=w.max_price_cents,
        enabled=w.enabled,
        user_id=w.user_id,
    )


def _request_retro(conn: Database, wish_id: int) -> None:
    """Drop the wish's retro run so the collector reruns it; two sequential transactions."""
    offer_repo(conn).delete_retro_run(wish_id)
    bump_state_version(conn, "wishlist")


def _wish_card_stats(conn: Database, wish_ids: Sequence[int]) -> Mapping[int, WishCardStats]:
    return {
        wid: WishCardStats(
            last_price_cents=s.last_cents,
            match_count=s.match_count,
            sparkline_svg=sparkline_svg(s.recent_prices) if s.recent_prices else "",
            previous_price_cents=s.recent_prices[-2] if len(s.recent_prices) > 1 else None,
        )
        for wid, s in offer_queries(conn).summaries(wish_ids).items()
    }


def _api_wish_stats(conn: Database, wish_ids: Sequence[int]) -> Mapping[int, WishStats]:
    return {
        wid: WishStats(s.last_cents, s.match_count, s.recent_prices)
        for wid, s in offer_queries(conn).summaries(wish_ids).items()
    }


def _last_messages(conn: Database, channel_ids: Sequence[int]) -> Mapping[int, datetime]:
    return ingestion_queries(conn).last_message_at(channel_ids)


def _wish_deleted(conn: Database, wish_id: int) -> None:
    offer_repo(conn).delete_wish_data(wish_id)


def _active_channels(conn: Database) -> list[tuple[int, str, int, datetime]]:
    return [
        (c.telegram_id, c.name or c.ref, c.silent_after_hours, c.created_at)
        for c in channel_repo(conn).list_enabled_active()
        if c.telegram_id is not None
    ]


def _recent_failures(conn: Database) -> list[tuple[str, str, datetime]]:
    names = _wish_names(conn)
    return [
        (names.get(a.wish_id, f"#{a.wish_id}"), a.status.value, a.created_at)
        for a in alert_queries(conn).recent_failures(_RECENT_FAILURES)
    ]


def _enrich_status(conn: Database) -> dict[str, object] | None:
    beat = link_repo(conn).heartbeat()
    if beat is None:
        return None
    return {"last_run_at": beat.last_run_at, "pending": beat.pending, "blocked": beat.blocked}


def _notifier_status(conn: Database) -> dict[str, object] | None:
    try:
        row = notifier_state(conn).get()
    except Exception as exc:
        if not is_storage_unavailable(exc):
            raise
        return None
    if row is None:
        return None
    return {"status": row[0].value, "detail": row[1]}


def _seed_admin(settings: Settings) -> None:
    """Fill the seeded admin from WEB_PASSWORD_HASH / ALERT_CHAT_ID; skip an unmigrated database."""
    try:
        conn = open_database(settings)
        try:
            ensure_admin(
                user_repo(conn),
                password_hash=settings.web_password_hash,
                chat_id=settings.alert_chat_id,
            )
        finally:
            close_database(conn)
    except Exception as exc:
        if not is_storage_unavailable(exc):
            raise
        log.warning("admin_seed_skipped")


def _apply_theme(response: Response, mode: str) -> None:
    response.set_cookie(
        THEME_COOKIE, mode, max_age=THEME_MAX_AGE, path="/", samesite="lax", httponly=True
    )


def create_app(
    settings: Settings | None = None,
    clock: Clock | None = None,
    tester: Tester | None = None,
    push_sender: PushSender | None = None,
    spa_dir: Path | None = None,
) -> FastAPI:
    settings = settings or load_settings(os.environ)
    if not settings.web_secret_key:
        raise ValueError("WEB_SECRET_KEY is required to run the web app")
    _seed_admin(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        if app.state.engine is not None:  # close the Postgres pool cleanly on shutdown
            app.state.engine.dispose()

    app = FastAPI(
        title="Velkgram", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    # same_site="lax" keeps the session when a link (e.g. a Telegram alert) opens the app,
    # yet the browser still withholds the cookie on cross-site POSTs, which is the CSRF
    # protection for forms. Keep every state-changing route off GET.
    app.add_middleware(ApiBodyLimit)
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.web_secret_key,
        same_site="lax",
        https_only=settings.web_https_only,
    )
    templates = _build_templates(settings.app_timezone)
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url) if settings.database_url else None
    app.state.templates = templates
    clock = clock or SystemClock()
    app.state.clock = clock
    app.state.tester = tester or TelegramTester(settings)
    throttle = LoginThrottle(clock)
    app.state.login_throttle = throttle

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request) -> Response:
        return templates.TemplateResponse(request, "login.html", {"error": None})

    @app.post("/login")
    def login(
        request: Request,
        conn: Annotated[Database, Depends(get_conn)],
        username: str = Form(""),
        password: str = Form(""),
    ) -> Response:
        commands = UserCommands(user_repo(conn), clock, hash_password, verify_password)
        found: list[User] = []

        def verify() -> bool:
            user = commands.authenticate(username, password)
            if user is not None and user.id is not None:
                found.append(user)
            return bool(found)

        outcome = throttle.attempt(verify, key=username.strip().lower()[:64])
        if outcome == "locked":
            return templates.TemplateResponse(
                request,
                "login.html",
                {"error": "Muitas tentativas. Tente novamente em alguns minutos."},
                status_code=429,
            )
        if outcome == "fail":
            return templates.TemplateResponse(
                request,
                "login.html",
                {"error": "Usuário ou senha incorretos"},
                status_code=401,
            )
        start_session(request, found[0])
        return RedirectResponse("/", status_code=303)

    @app.post("/logout")
    def logout(request: Request) -> Response:
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    @app.post("/theme", dependencies=[Depends(require_user)])
    def set_theme(mode: str = Form(""), next: str = Form("/")) -> Response:
        if mode not in THEME_MODES:
            raise HTTPException(status_code=400, detail="Tema inválido")
        response = RedirectResponse(safe_next(next), status_code=303)
        _apply_theme(response, mode)
        return response

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> Response:
        # From the site root (not /static) so its scope covers every page.
        return FileResponse(
            _STATIC_DIR / "sw.js",
            media_type="text/javascript",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
        )

    app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")
    mount_spa(app, spa_dir)

    def make_commands(conn: Database) -> UserCommands:
        return UserCommands(user_repo(conn), clock, hash_password, verify_password)

    async def send_test(chat_id: int) -> str | None:
        return await app.state.tester.send_one(chat_id)

    async def send_test_many(chat_ids: Sequence[int]) -> dict[int, str | None]:
        return await app.state.tester.send_many(chat_ids)

    sender: PushSender | None = None
    if settings.push_enabled:
        templates.env.globals["push_enabled"] = True
        sender = push_sender or PyWebPushSender(
            settings.vapid_private_key or "", settings.vapid_subject or ""
        )
        app.include_router(
            build_push_router(
                get_conn=get_conn,
                current_user=require_user,
                public_key=settings.vapid_public_key or "",
                make_store=push_subscriptions,
                make_notifier=lambda conn: WebPushNotifier(
                    sender,
                    push_subscriptions(conn),
                    AccountsActiveUsers(user_repo(conn)),
                ),
                clock=clock,
            ),
            prefix="/push",
            dependencies=[Depends(require_user)],
        )
    app.include_router(
        build_profile_router(
            get_conn=get_conn,
            current_user=require_user,
            templates=templates,
            make_commands=make_commands,
            send_test=send_test,
            start_session=start_session,
        ),
        prefix="/perfil",
        dependencies=[Depends(require_user)],
    )
    app.include_router(
        build_users_router(
            get_conn=get_conn,
            admin_user=require_admin,
            templates=templates,
            make_commands=make_commands,
            make_repo=user_repo,
            send_test_many=send_test_many,
        ),
        prefix="/usuarios",
        dependencies=[Depends(require_admin)],
    )
    app.include_router(
        build_wishlist_router(
            get_conn=get_conn,
            current_user=require_user,
            templates=templates,
            make_repo=wish_repo,
            summaries=_wish_card_stats,
            on_deleted=_wish_deleted,
        ),
        prefix="/wishes",
        dependencies=[Depends(require_user)],
    )
    app.include_router(
        build_channels_router(
            get_conn=get_conn,
            templates=templates,
            make_repo=channel_repo,
            clock=clock,
            last_messages=_last_messages,
        ),
        prefix="/channels",
        dependencies=[Depends(require_admin)],
    )
    app.include_router(
        build_alerts_router(
            get_conn=get_conn,
            current_user=require_user,
            user_wish_ids=_user_wish_ids,
            templates=templates,
            make_queries=alert_queries,
            wish_names=_wish_names,
            channel_names=_channel_names,
            product_links=lambda conn, pairs: offer_queries(conn).product_links(pairs),
        ),
        prefix="/alerts",
        dependencies=[Depends(require_user)],
    )
    app.include_router(
        build_status_router(
            get_conn=get_conn,
            templates=templates,
            make_queries=ingestion_queries,
            channels=_active_channels,
            recent_failures=_recent_failures,
            clock=clock,
            enrich_status=_enrich_status,
            notifier_status=_notifier_status,
        ),
        prefix="/status",
        dependencies=[Depends(require_admin)],
    )
    images = FsImageStore(settings.images_path)
    # Included after the wishlist router so `/wishes/new` wins over `/wishes/{id}`.
    app.include_router(
        build_offers_router(
            get_conn=get_conn,
            current_user=require_user,
            templates=templates,
            make_queries=offer_queries,
            channel_names=_channel_names,
            get_wish=_wish_info,
            request_retro=_request_retro,
            clock=clock,
            tz=settings.app_timezone,
            retention_days=settings.retention_days,
            image_copy=lambda channel_id, message_id: images.get(channel_id, message_id),
            post_image_url=lambda conn, channel_id, message_id: post_image_repo(conn).get(
                channel_id, message_id
            ),
        ),
        dependencies=[Depends(require_user)],
    )
    install_api_errors(app)
    api = build_api_router(current_user=require_api_user, docs=settings.web_api_docs)
    api.include_router(
        build_auth_router(
            get_conn=get_conn,
            current_user=require_api_user,
            make_commands=make_commands,
            attempt_login=lambda verify, key: throttle.attempt(verify, key=key),
            start_session=start_session,
            theme_of=lambda request: request.cookies.get(THEME_COOKIE, "system"),
            push_available=settings.push_enabled,
        )
    )
    api.include_router(
        build_offers_api_router(
            get_conn=get_conn,
            make_queries=offer_queries,
            channel_names=_channel_names,
            clock=clock,
            tz=settings.app_timezone,
        ),
        dependencies=[Depends(require_api_user)],
    )
    api.include_router(
        build_wish_history_router(
            get_conn=get_conn,
            current_user=require_api_user,
            make_queries=offer_queries,
            channel_names=_channel_names,
            get_wish=_wish_info,
            request_retro=_request_retro,
            clock=clock,
            tz=settings.app_timezone,
        ),
    )
    api.include_router(
        build_profile_api_router(
            get_conn=get_conn,
            current_user=require_api_user,
            make_commands=make_commands,
            send_test=send_test,
            start_session=start_session,
            apply_theme=_apply_theme,
        )
    )
    api.include_router(
        build_wishes_api_router(
            get_conn=get_conn,
            current_user=require_api_user,
            make_repo=wish_repo,
            summaries=_api_wish_stats,
            on_deleted=_wish_deleted,
        )
    )
    api.include_router(
        build_users_api_router(
            get_conn=get_conn,
            admin_user=require_api_admin,
            make_commands=make_commands,
            make_repo=user_repo,
            send_test_many=send_test_many,
        )
    )
    api.include_router(
        build_channels_api_router(
            get_conn=get_conn,
            admin_user=require_api_admin,
            make_repo=channel_repo,
            clock=clock,
            last_messages=_last_messages,
        )
    )
    api.include_router(
        build_system_router(
            get_conn=get_conn,
            admin_user=require_api_admin,
            make_queries=ingestion_queries,
            channels=_active_channels,
            recent_failures=_recent_failures,
            clock=clock,
            enrich_status=_enrich_status,
            notifier_status=_notifier_status,
        )
    )
    api.include_router(
        build_alerts_api_router(
            get_conn=get_conn,
            current_user=require_api_user,
            make_queries=alert_queries,
            user_wish_ids=_user_wish_ids,
            wish_names=_wish_names,
            channel_names=_channel_names,
            product_links=lambda conn, pairs: offer_queries(conn).product_links(pairs),
        )
    )
    if sender is not None:  # Web Push is configured
        push_sender_in_use = sender
        api.include_router(
            build_push_api_router(
                get_conn=get_conn,
                current_user=require_api_user,
                public_key=settings.vapid_public_key or "",
                make_store=push_subscriptions,
                make_notifier=lambda conn: WebPushNotifier(
                    push_sender_in_use,
                    push_subscriptions(conn),
                    AccountsActiveUsers(user_repo(conn)),
                ),
                clock=clock,
            )
        )
    app.include_router(api)
    return app
