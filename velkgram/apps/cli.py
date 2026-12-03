"""Command-line entry point: `velkgram <command>`."""

import argparse
import asyncio
import getpass
import os
import signal
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

from telethon.sessions import StringSession

from velkgram.accounts import InvalidUser, Role, UserCommands, UserRepository, ensure_admin
from velkgram.alerting.adapters.notify_telegram import TelegramBotNotifier
from velkgram.alerting.adapters.vapid_keys import generate_vapid_keys
from velkgram.alerting.ports.notifier import NotifierError
from velkgram.alerting.ports.notifier_state import NotifierStatus
from velkgram.apps import notifier_wiring
from velkgram.apps.backup import BackupError, PgDumpTool, S3BackupStore, run_backup
from velkgram.apps.enrichment import run_post_images
from velkgram.apps.migrate_data import MigrateDataError, migrate_data
from velkgram.apps.notifier_wiring import ChatHolder, MemoryNotifierStateStore
from velkgram.apps.storage import (
    alert_queries,
    close_database,
    ingestion_queries,
    link_repo,
    migrate,
    notifier_state,
    offer_queries,
    offer_repo,
    open_database,
    user_repo,
    wish_repo,
)
from velkgram.apps.web.auth import hash_password, verify_password
from velkgram.ingestion.adapters.telethon.client import build_client
from velkgram.offers import LinkEnricher, OfferBuilder, rebuild_offers
from velkgram.offers.adapters.http.channel_pages import HttpxChannelPages
from velkgram.offers.adapters.http.fetcher import HttpxFetcher, configure_fetch_logging
from velkgram.offers.adapters.http.image_downloader import HttpxImageDownloader
from velkgram.offers.adapters.ingestion_api import IngestionApiMessageSource
from velkgram.offers.adapters.wishlist_api import WishlistApiWishReader
from velkgram.offers.ports.fetcher import Fetcher
from velkgram.offers.ports.image_files import ImageDownloader
from velkgram.offers.ports.post_images import ChannelPages
from velkgram.offers.ports.queries import FeedFilter
from velkgram.offers.web.format import brl
from velkgram.reporting.adapters.alerting_api import AlertingAlertStats, price_extractor
from velkgram.reporting.adapters.ingestion_api import IngestionMessageStats
from velkgram.reporting.services.metrics import build_report
from velkgram.reporting.services.render import render_report
from velkgram.shared.adapters.clock_system import SystemClock
from velkgram.shared.config import Settings, load_settings
from velkgram.shared.db import Database, make_engine
from velkgram.shared.logging import configure_logging


def _migrate_data(args: argparse.Namespace) -> int:
    settings = load_settings(os.environ)
    if not settings.database_url:
        print("DATABASE_URL is not set: nothing to copy into", file=sys.stderr)
        return 2
    engine = make_engine(settings.database_url, pool_size=2)
    try:
        report = migrate_data(
            Path(args.source), engine, force_truncate=args.force_truncate, progress=print
        )
    except MigrateDataError as exc:
        print(f"migrate-data failed: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print("verified:")
    for line in report.lines():
        print(f"  {line}")
    return 0


def _backup(_args: argparse.Namespace) -> int:
    settings = load_settings(os.environ)
    if not settings.backup_configured:
        print(
            "backup needs DATABASE_URL, BACKUP_S3_BUCKET, BACKUP_S3_ACCESS_KEY_ID and "
            "BACKUP_S3_SECRET_ACCESS_KEY",
            file=sys.stderr,
        )
        return 2
    assert settings.database_url is not None
    try:
        key, deleted = run_backup(
            PgDumpTool(settings.database_url),
            S3BackupStore(settings),
            prefix=settings.backup_prefix,
            keep=settings.backup_keep,
            now=datetime.now(UTC),
        )
    except BackupError as exc:
        print(f"backup failed: {exc}", file=sys.stderr)
        return 1
    print(f"backup uploaded: {key} (pruned {len(deleted)} older)")
    return 0


def _migrate(_args: argparse.Namespace) -> int:
    settings = load_settings(os.environ)
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = open_database(settings)
    try:
        applied = migrate(conn)
        ensure_admin(
            user_repo(conn),
            password_hash=settings.web_password_hash,
            chat_id=settings.alert_chat_id,
        )
    finally:
        close_database(conn)
    for name in applied:
        print(name)
    if settings.database_url:
        print("schema is at the latest Alembic revision")
    elif not applied:
        print("no pending migrations")
    return 0


async def _login() -> None:
    settings = load_settings(os.environ)
    client = build_client(replace(settings, tg_session=None))
    try:
        await client.start()  # type: ignore[misc]
        print(StringSession.save(client.session))  # type: ignore[arg-type]
    finally:
        await client.disconnect()  # type: ignore[misc]


def _login_cmd(_args: argparse.Namespace) -> int:
    asyncio.run(_login())
    return 0


def _vapid_keys(_args: argparse.Namespace) -> int:
    private, public = generate_vapid_keys()
    print(f"VAPID_PRIVATE_KEY={private}")
    print(f"VAPID_PUBLIC_KEY={public}")
    print("# Also set VAPID_SUBJECT to a contact for the push services,")
    print("# e.g. VAPID_SUBJECT=mailto:you@example.com")
    return 0


def _hash_password(_args: argparse.Namespace) -> int:
    first = getpass.getpass("Password: ")
    if not first:
        print("password must not be empty", file=sys.stderr)
        return 1
    if getpass.getpass("Repeat password: ") != first:
        print("passwords do not match", file=sys.stderr)
        return 1
    print(hash_password(first))
    return 0


def _read_new_password() -> str | None:
    first = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != first:
        print("passwords do not match", file=sys.stderr)
        return None
    return first


def _user_cmd(args: argparse.Namespace) -> int:
    settings = load_settings(os.environ)
    conn = open_database(settings)
    try:
        migrate(conn)
        repo = user_repo(conn)
        commands = UserCommands(repo, SystemClock(), hash_password, verify_password)
        try:
            return _run_user_action(args, repo, commands)
        except InvalidUser as e:
            print(e.message_pt, file=sys.stderr)
            return 1
    finally:
        close_database(conn)


def _run_user_action(args: argparse.Namespace, repo: UserRepository, commands: UserCommands) -> int:
    action: str = args.action
    if action == "list":
        for u in repo.list_all():
            state = "active" if u.enabled else "disabled"
            chat = u.telegram_chat_id if u.telegram_chat_id is not None else "-"
            print(f"{u.id}\t{u.username}\t{u.role.value}\t{state}\tchat={chat}")
        return 0
    user = repo.get_by_username(args.name)
    if action == "add":
        password = _read_new_password()
        if password is None:
            return 1
        commands.create(args.name, password, Role.ADMIN if args.admin else Role.USER)
        return 0
    if user is None or user.id is None:
        print(f"unknown user: {args.name}", file=sys.stderr)
        return 1
    if action == "passwd":
        password = _read_new_password()
        if password is None:
            return 1
        commands.set_password(user.id, password)
    elif action in ("disable", "enable"):
        commands.set_enabled(user.id, action == "enable")
    elif action == "chat":
        try:
            commands.set_chat_id(user.id, int(args.chat_id))
        except ValueError:
            print("chat id must be an integer", file=sys.stderr)
            return 1
    return 0


_GROUP_OVERLAP = 0.7


def _overlapping(
    group: frozenset[tuple[int, int]], seen: Sequence[frozenset[tuple[int, int]]]
) -> int | None:
    """Index of a listed group that mostly contains `group` (or is mostly contained by it).

    That is the same product seen from another offer's title: the vetoes depend on which title
    is the base, so the sets differ a little. None when `group` is a new product.
    """
    for i, other in enumerate(seen):
        if len(group & other) / min(len(group), len(other)) >= _GROUP_OVERLAP:
            return i
    return None


def _products(args: argparse.Namespace) -> int:
    """List the products that have a page with the same product in several stores."""
    settings = load_settings(os.environ)
    conn = open_database(settings)
    try:
        migrate(conn)
        queries = offer_queries(conn)
        page = queries.feed(FeedFilter(None, None, None, (), False, None), None, args.scan)
        groups: list[frozenset[tuple[int, int]]] = []
        entries: list[tuple[int, str]] = []  # (stores, line), parallel to `groups`
        for card in page.cards:
            product = queries.same_product(card.channel_id, card.message_id)
            if product is None or not product.offers:
                continue
            group = frozenset((o.channel_id, o.message_id) for o in product.offers)
            stores = len({o.store for o in product.offers})
            prices = [o.price_cents for o in product.offers]
            word = "loja" if stores == 1 else "lojas"
            path = f"{args.base_url.rstrip('/')}/produto/{card.channel_id}/{card.message_id}"
            span = f"{brl(min(prices))} a {brl(max(prices))}"
            line = f"{path}  {stores} {word}  {span}  {product.title[:70]}"
            at = _overlapping(group, groups)
            if at is None:
                groups.append(group)
                entries.append((stores, line))
            elif len(group) > len(groups[at]):  # keep the fuller view of the same product
                groups[at] = group
                entries[at] = (stores, line)
    finally:
        close_database(conn)
    rows = [e for e in entries if e[0] >= args.min_stores]
    if not rows:
        print(
            f"Nenhum produto com {args.min_stores} ou mais lojas encontrado. "
            "Se você acabou de atualizar, rode 'velkgram rebuild-offers' primeiro."
        )
        return 0
    rows.sort(key=lambda r: -r[0])  # most stores first; newest first within a tie (stable)
    for _, line in rows[: args.limit]:
        print(line)
    return 0


def _collector(_args: argparse.Namespace) -> int:
    from velkgram.apps.collector.main import main as collector_main

    asyncio.run(collector_main())
    return 0


def _serve(_args: argparse.Namespace) -> int:
    from velkgram.apps.serve import serve

    return serve()


def _report(args: argparse.Namespace) -> int:
    since: date = args.since
    until: date = args.until or datetime.now(UTC).date()
    settings = load_settings(os.environ)
    conn = open_database(settings)
    try:
        report = build_report(
            IngestionMessageStats(ingestion_queries(conn)),
            AlertingAlertStats(alert_queries(conn)),
            price_extractor(),
            since,
            until,
            args.price_per_mtok,
        )
    finally:
        close_database(conn)
    print(render_report(report), end="")
    return 0


def cmd_rebuild_offers(_args: argparse.Namespace) -> int:
    settings = load_settings(os.environ)
    conn = open_database(settings)
    try:
        migrate(conn)
        builder = OfferBuilder(
            offer_repo(conn),
            WishlistApiWishReader(wish_repo(conn)),
            SystemClock(),
        )
        built = rebuild_offers(IngestionApiMessageSource(ingestion_queries(conn)), builder)
    finally:
        close_database(conn)
    print(f"rebuilt {built} offers")
    return 0


def _make_fetcher() -> Fetcher:
    return HttpxFetcher()


def _make_channel_pages() -> ChannelPages:
    return HttpxChannelPages()


def _make_image_downloader() -> ImageDownloader:
    return HttpxImageDownloader()


def _run_post_images(settings: Settings, stop: threading.Event) -> None:
    run_post_images(settings, stop, _make_channel_pages, _make_image_downloader)


def cmd_enrich(args: argparse.Namespace) -> int:
    settings = load_settings(os.environ)
    configure_logging(settings.log_level)
    configure_fetch_logging()
    conn = open_database(settings)
    stop = threading.Event()
    previous = signal.signal(signal.SIGTERM, lambda _signum, _frame: stop.set())
    try:
        migrate(conn)
        enricher = LinkEnricher(link_repo(conn), _make_fetcher(), SystemClock())
        images: threading.Thread | None = None
        if not args.once:  # a one-shot batch is only about links
            images = threading.Thread(
                target=_run_post_images, args=(settings, stop), name="post-images", daemon=True
            )
            images.start()
        try:
            done = enricher.run(stop, limit=args.limit, until_idle=args.once)
        finally:
            stop.set()
            if images is not None:
                images.join(timeout=20)
    finally:
        signal.signal(signal.SIGTERM, previous)
        close_database(conn)
    print(f"enriched {done} links")
    return 0


async def _notify_test(settings: Settings, conn: Database) -> int:
    # Never connects the user session: a second connection on the collector's TG_SESSION can
    # raise AuthKeyDuplicatedError and stop the live collector. Status writes go to a throwaway
    # in-memory store so a diagnostic never changes what the Status page shows.
    clock = SystemClock()
    holder = ChatHolder(settings.alert_chat_id, notifier_state(conn).get_chat_id())
    state = MemoryNotifierStateStore()
    if holder.resolve(state) is None:
        print("falhou: sem chat (defina ALERT_CHAT_ID ou rode o coletor uma vez)")
        return 1
    token = settings.alert_bot_token
    if token is None:
        raise ValueError("ALERT_BOT_TOKEN is required when NOTIFIER=telegram")
    state.set(NotifierStatus.ERROR, "iniciando", clock.now())
    bot = TelegramBotNotifier(
        notifier_wiring.make_bot_client(settings),
        token,
        chat_id=lambda: holder.resolve(state),
        state=state,
        clock=clock,
    )
    try:
        await bot.notify_system("Velkgram: teste de alerta ✅")
    except NotifierError as exc:
        row = state.get()
        if row is not None and row[0] is NotifierStatus.NEEDS_START:
            print("falhou: abra o bot no Telegram e toque em Iniciar")
            return 1
        detail = row[1] if row is not None else None
        suffix = f" ({detail})" if detail and detail != str(exc) else ""
        print(f"falhou: {exc}{suffix}")
        return 1
    finally:
        await bot.aclose()
    print("enviado")
    return 0


def cmd_notify_test(_args: argparse.Namespace) -> int:
    settings = load_settings(os.environ)
    configure_logging(settings.log_level)
    if settings.notifier != "telegram":
        print("NOTIFIER is not telegram; nothing to test", file=sys.stderr)
        return 2
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = open_database(settings)
    try:
        migrate(conn)
        return asyncio.run(_notify_test(settings, conn))
    finally:
        close_database(conn)


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid date {value!r} (expected YYYY-MM-DD)") from None


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "migrate": _migrate,
    "migrate-data": _migrate_data,
    "backup": _backup,
    "login": _login_cmd,
    "hash-password": _hash_password,
    "vapid-keys": _vapid_keys,
    "collector": _collector,
    "products": _products,
    "user": _user_cmd,
    "serve": _serve,
    "report": _report,
    "rebuild-offers": cmd_rebuild_offers,
    "enrich": cmd_enrich,
    "notify-test": cmd_notify_test,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="velkgram")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply pending database migrations")
    sub.add_parser("backup", help="pg_dump the Postgres database into the S3-compatible bucket")
    copy = sub.add_parser(
        "migrate-data", help="copy a SQLite database into the (empty) Postgres one"
    )
    copy.add_argument("--from", dest="source", required=True, help="path of the SQLite file")
    copy.add_argument(
        "--force-truncate",
        action="store_true",
        help="empty the Postgres tables first when they already hold data",
    )
    sub.add_parser("login", help="interactive Telegram login; prints a StringSession")
    sub.add_parser("hash-password", help="hash a web password for WEB_PASSWORD_HASH")
    sub.add_parser("vapid-keys", help="generate a VAPID key pair for web push")
    sub.add_parser("collector", help="run the Telegram collector")
    products = sub.add_parser(
        "products", help="list products compared across stores, with page paths"
    )
    products.add_argument("--min-stores", type=int, default=2, help="at least this many stores")
    products.add_argument("--limit", type=int, default=30, help="how many lines to print")
    products.add_argument("--scan", type=int, default=800, help="how many recent cards to look at")
    products.add_argument(
        "--base-url", default="", help="print full links, e.g. https://x.up.railway.app"
    )
    user = sub.add_parser("user", help="manage web accounts")
    actions = user.add_subparsers(dest="action", required=True)
    add = actions.add_parser("add", help="create an account (prompts for the password)")
    add.add_argument("name")
    add.add_argument("--admin", action="store_true", help="give the account the admin role")
    for name, text in (
        ("passwd", "set a new password"),
        ("disable", "block logins for the account"),
        ("enable", "allow logins again"),
    ):
        actions.add_parser(name, help=text).add_argument("name")
    chat = actions.add_parser("chat", help="set the Telegram chat id that receives the alerts")
    chat.add_argument("name")
    chat.add_argument("chat_id")
    actions.add_parser("list", help="list the accounts")
    sub.add_parser("serve", help="migrate, then run collector, enricher and web in one container")
    sub.add_parser("rebuild-offers", help="rebuild offers and wish matches from stored messages")
    sub.add_parser("notify-test", help="send a test alert through the Telegram bot")
    enrich = sub.add_parser(
        "enrich",
        help="follow offer links to learn store, title and image (the collector already runs one)",
    )
    enrich.add_argument("--once", action="store_true", help="exit once nothing is due")
    enrich.add_argument("--limit", type=int, default=None, help="stop after N links")
    report = sub.add_parser("report", help="usage report: volume, alerts, latency, token cost")
    report.add_argument("--since", type=_date, required=True, help="YYYY-MM-DD (UTC)")
    report.add_argument("--until", type=_date, default=None, help="YYYY-MM-DD (UTC), inclusive")
    report.add_argument("--price-per-mtok", type=float, default=None, help="USD per 1M tokens")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return COMMANDS[args.command](args)
