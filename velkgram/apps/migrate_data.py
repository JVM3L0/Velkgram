"""One-shot copy of the SQLite database into an empty Postgres one (the cutover).

The SQLite file is opened read-only. Everything is written in ONE Postgres transaction, so a
failure (a constraint, a count or checksum mismatch) leaves the target untouched. Re-running
needs `--force-truncate`, which empties the target tables first.
"""

import json
import logging
import sqlite3
import zlib
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Engine, Table, insert, select, text

from velkgram.accounts.adapters.postgres.tables import users
from velkgram.alerting.adapters.postgres.tables import (
    alert_suppressions,
    alerts,
    notifier_state,
    push_subscriptions,
)
from velkgram.channels.adapters.postgres.tables import channels
from velkgram.ingestion.adapters.postgres.tables import (
    collector_heartbeat,
    ingestion_cursors,
    message_versions,
    messages,
)
from velkgram.offers.adapters.postgres.repository import MAX_INDEXED_LINK_BYTES
from velkgram.offers.adapters.postgres.tables import (
    link_enrich_state,
    offer_codes,
    offer_matches,
    offers,
    post_images,
    product_links,
    retro_runs,
)
from velkgram.shared.adapters.postgres.tables import state_versions
from velkgram.wishlist.adapters.postgres.tables import wishes

log = logging.getLogger(__name__)

BATCH = 2000
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class MigrateDataError(Exception):
    """The copy cannot proceed or did not verify; nothing was written."""


@dataclass
class Notes:
    """Counters for values the copy had to change or rows it had to skip."""

    nul_bytes_removed: int = 0
    coupons_invalid_json: int = 0
    links_too_long_nulled: int = 0
    product_links_too_long_skipped: int = 0

    def lines(self) -> list[str]:
        return [f"{k}: {v}" for k, v in vars(self).items() if v]


@dataclass(frozen=True)
class TableCopy:
    table: Table
    order_by: str
    # column name -> converter name ("ts", "flag", "coupons", "link"); others copy as they are
    convert: dict[str, str] = field(default_factory=dict)
    check: tuple[str, ...] = ()  # columns in the checksum (the key plus the values at risk)
    identity: bool = False  # has an `id` identity column whose sequence must be reset
    skip_id: bool = False  # SQLite has no id column: let Postgres number the rows


def _ts(c: str) -> dict[str, str]:
    return dict.fromkeys(c.split(), "ts")


def _flags(c: str) -> dict[str, str]:
    return dict.fromkeys(c.split(), "flag")


# Parents first; the order is also the order of the report. `schema_migrations` is not copied.
PLAN: tuple[TableCopy, ...] = (
    TableCopy(
        users,
        "id",
        {**_ts("created_at"), **_flags("enabled")},
        ("id", "username", "role", "telegram_chat_id", "enabled", "created_at"),
        identity=True,
    ),
    TableCopy(state_versions, "name", {}, ("name", "version")),
    TableCopy(
        channels,
        "id",
        {**_ts("created_at"), **_flags("enabled")},
        ("id", "ref", "telegram_id", "enabled", "created_at"),
        identity=True,
    ),
    TableCopy(
        wishes,
        "id",
        {**_ts("created_at updated_at"), **_flags("enabled")},
        ("id", "name", "max_price_cents", "enabled", "user_id", "created_at"),
        identity=True,
    ),
    TableCopy(
        messages,
        "channel_id, message_id",
        {**_ts("date received_at deleted_at processed_at"), **_flags("has_photo")},
        ("channel_id", "message_id", "date", "has_photo", "deleted_at", "processed_at"),
    ),
    TableCopy(
        message_versions,
        "channel_id, message_id, version",
        {**_ts("edited_at"), **_flags("sold_out_hint")},
        ("channel_id", "message_id", "version", "edited_at", "sold_out_hint"),
    ),
    TableCopy(
        ingestion_cursors,
        "channel_id",
        _ts("updated_at"),
        ("channel_id", "last_message_id", "updated_at"),
    ),
    TableCopy(
        collector_heartbeat,
        "id",
        _ts("last_seen"),
        ("id", "last_seen", "connection_state", "messages_seen", "alerts_sent"),
    ),
    TableCopy(
        alerts,
        "id",
        {**_ts("created_at sent_at"), **_flags("price_unknown over_max")},
        ("id", "wish_id", "channel_id", "message_id", "price_cents", "status", "created_at"),
        identity=True,
    ),
    TableCopy(
        alert_suppressions,
        "rowid",
        _ts("created_at"),
        ("channel_id", "message_id", "wish_id", "rule", "matched_alert_id", "created_at"),
        skip_id=True,
        identity=True,
    ),
    TableCopy(notifier_state, "id", _ts("updated_at"), ("id", "status", "chat_id", "updated_at")),
    TableCopy(
        push_subscriptions,
        "id",
        _ts("created_at"),
        ("id", "user_id", "endpoint", "created_at"),
        identity=True,
    ),
    TableCopy(
        offers,
        "id",
        {
            **_ts("posted_at updated_at"),
            **_flags("has_photo sold_out deleted comparable"),
            "coupons": "coupons",
            "main_link": "link",
        },
        (
            "id",
            "channel_id",
            "message_id",
            "posted_at",
            "price_cents",
            "store",
            "main_link",
            "sold_out",
            "deleted",
            "comparable",
            "kind",
        ),
        identity=True,
    ),
    TableCopy(
        offer_matches,
        "wish_id, channel_id, message_id",
        _ts("posted_at matched_at"),
        ("wish_id", "channel_id", "message_id", "price_cents", "posted_at"),
    ),
    TableCopy(
        retro_runs,
        "wish_id",
        _ts("started_at finished_at"),
        ("wish_id", "fingerprint", "status", "started_at"),
    ),
    TableCopy(
        product_links,
        "id",
        _ts("next_try_at fetched_at created_at offer_posted_at"),
        ("id", "url", "store", "product_id", "status", "page_price_cents"),
        identity=True,
    ),
    TableCopy(
        link_enrich_state, "id", _ts("last_run_at"), ("id", "pending", "done", "failed", "blocked")
    ),
    TableCopy(
        post_images,
        "channel_id, message_id",
        _ts("fetched_at"),
        ("channel_id", "message_id", "url"),
    ),
    TableCopy(
        offer_codes, "channel_id, message_id, code", {}, ("channel_id", "message_id", "code")
    ),
)

_SEED_ONLY = {"users", "state_versions"}


def parse_ts(value: str | None) -> datetime | None:
    """An ISO-8601 string (with `Z`, an offset, or none: UTC) as an aware datetime."""
    if value is None:
        return None
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def _clean(value: Any, notes: Notes) -> Any:
    if isinstance(value, str) and "\x00" in value:
        notes.nul_bytes_removed += 1
        return value.replace("\x00", "")
    return value


def _convert(kind: str, value: Any, notes: Notes) -> Any:
    if value is None:
        return None
    if kind == "ts":
        return parse_ts(value)
    if kind == "flag":
        return bool(value)
    if kind == "coupons":
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            notes.coupons_invalid_json += 1
            return None
        if not isinstance(parsed, list):
            notes.coupons_invalid_json += 1
            return None
        return [_clean(str(c), notes) for c in parsed]
    if kind == "link":
        if len(str(value).encode()) > MAX_INDEXED_LINK_BYTES:
            notes.links_too_long_nulled += 1
            return None
        return value
    raise AssertionError(kind)


def _rows(source: sqlite3.Connection, spec: TableCopy, notes: Notes) -> Iterator[dict[str, Any]]:
    names = [c.name for c in spec.table.c if c.computed is None]
    if spec.skip_id:
        names = [n for n in names if n != "id"]
    cursor = source.execute(
        f"SELECT {', '.join(names)} FROM {spec.table.name} ORDER BY {spec.order_by}"
    )
    while batch := cursor.fetchmany(BATCH):
        for raw in batch:
            row = {}
            for name, value in zip(names, raw, strict=True):
                kind = spec.convert.get(name)
                row[name] = _convert(kind, value, notes) if kind else _clean(value, notes)
            if (
                spec.table.name == "product_links"
                and len(row["url"].encode()) > MAX_INDEXED_LINK_BYTES
            ):
                notes.product_links_too_long_skipped += 1
                continue
            yield row


def _canon(value: Any) -> str:
    if isinstance(value, datetime):
        return str((value.astimezone(UTC) - _EPOCH) // timedelta(microseconds=1))
    if isinstance(value, bool):
        return str(int(value))
    return "NULL" if value is None else str(value)


def _checksum(rows: Iterator[Sequence[Any]]) -> tuple[int, int]:
    count = total = 0
    for row in rows:
        count += 1
        total = (total + zlib.crc32("\x1f".join(_canon(v) for v in row).encode())) % 2**64
    return count, total


def _is_pristine(conn: Connection) -> bool:
    for spec in PLAN:
        name = spec.table.name
        if name in _SEED_ONLY:
            continue
        if conn.execute(text(f"SELECT 1 FROM {name} LIMIT 1")).first() is not None:
            return False
    # `velkgram migrate` seeds the admin and fills its password hash and chat id from the
    # environment, so any admin row counts as untouched; another user does not.
    seeds = conn.execute(select(users.c.id, users.c.username)).all()
    if [tuple(r) for r in seeds] not in ([], [(1, "admin")]):
        return False
    versions = conn.execute(select(state_versions.c.version)).scalars().all()
    return all(v == 0 for v in versions)


def _reset_sequence(conn: Connection, table: str) -> None:
    conn.execute(
        text(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {table}), 1), "
            f"(SELECT MAX(id) FROM {table}) IS NOT NULL)"
        )
    )


@dataclass
class TableReport:
    name: str
    source_rows: int
    copied_rows: int
    checksum: int


@dataclass
class Report:
    tables: list[TableReport]
    notes: Notes

    def lines(self) -> list[str]:
        out = [
            f"{t.name}: {t.copied_rows} rows (checksum {t.checksum:016x} ok)" for t in self.tables
        ]
        return out + [f"note - {line}" for line in self.notes.lines()]


def _open_readonly(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise MigrateDataError(f"SQLite file not found: {path}")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
    conn.text_factory = lambda b: b.decode("utf-8", "replace")
    return conn


def _check_usernames(source: sqlite3.Connection) -> None:
    names = [r[0] for r in source.execute("SELECT username FROM users")]
    seen: dict[str, str] = {}
    for name in names:
        key = name.lower()
        if key in seen:
            raise MigrateDataError(f"usernames {seen[key]!r} and {name!r} collide ignoring case")
        seen[key] = name


def migrate_data(
    sqlite_path: Path,
    engine: Engine,
    *,
    force_truncate: bool = False,
    progress: Callable[[str], None] = lambda _line: None,
) -> Report:
    source = _open_readonly(sqlite_path)
    try:
        _check_usernames(source)
        notes = Notes()
        reports: list[TableReport] = []
        with engine.begin() as conn:
            if not _is_pristine(conn):
                if not force_truncate:
                    raise MigrateDataError(
                        "the target database already has data; use --force-truncate to replace it"
                    )
                names = ", ".join(spec.table.name for spec in PLAN)
                conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY"))
            else:  # the seed rows (admin, state versions) come from the source instead
                conn.execute(text("TRUNCATE users, state_versions RESTART IDENTITY"))
            for spec in PLAN:
                reports.append(_copy_table(source, conn, spec, notes))
                progress(f"{spec.table.name}: {reports[-1].copied_rows} rows")
            for spec in PLAN:
                if spec.identity:
                    _reset_sequence(conn, spec.table.name)
        # A bulk load leaves the planner without statistics, and autovacuum may take a while to
        # collect them: until then it can pick a bad plan. Do it now, outside the transaction.
        try:
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.execute(text("ANALYZE"))
        except Exception:  # the copy is committed and verified; statistics only help speed
            log.warning("analyze_after_copy_failed")
        return Report(reports, notes)
    finally:
        source.close()


def _copy_table(
    source: sqlite3.Connection, conn: Connection, spec: TableCopy, notes: Notes
) -> TableReport:
    table = spec.table
    source_rows = int(source.execute(f"SELECT COUNT(*) FROM {table.name}").fetchone()[0])
    check_rows: list[tuple[Any, ...]] = []
    copied = 0
    batch: list[dict[str, Any]] = []

    def flush() -> None:
        nonlocal copied
        if batch:
            conn.execute(insert(table), batch)
            copied += len(batch)
            batch.clear()

    for row in _rows(source, spec, notes):
        check_rows.append(tuple(row[c] for c in spec.check))
        batch.append(row)
        if len(batch) >= BATCH:
            flush()
    flush()
    expected = _checksum(iter(check_rows))
    skipped = notes.product_links_too_long_skipped if table.name == "product_links" else 0
    if copied + skipped != source_rows:
        raise MigrateDataError(f"{table.name}: copied {copied} of {source_rows} rows")
    stored = _checksum(
        iter(conn.execute(select(*[table.c[c] for c in spec.check])).yield_per(5000))
    )
    if stored != expected:
        raise MigrateDataError(f"{table.name}: checksum mismatch after the copy")
    return TableReport(table.name, source_rows, copied, expected[1])
