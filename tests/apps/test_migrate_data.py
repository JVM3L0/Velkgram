"""`velkgram migrate-data`: the SQLite to Postgres copy, its conversions and its safety checks."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from velkgram.apps.cli import main as cli_main
from velkgram.apps.migrate_data import PLAN, MigrateDataError, migrate_data
from velkgram.apps.storage import MIGRATION_PACKAGES
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations

BIG_CH = -1002345678901
LONG_LINK = "https://x.test/" + "a1b2c3d4e5" * 300  # 3 KB: too long for an index entry
STAMP = "2026-03-01T12:00:00.123456Z"


def _seed(conn: sqlite3.Connection) -> None:
    def run(sql: str, *args: object) -> None:
        conn.execute(sql, args)

    run(
        "INSERT INTO users (id, username, password_hash, role, telegram_chat_id, enabled, "
        "created_at) VALUES (2, 'Ana', 'scrypt$x', 'user', ?, 1, ?)",
        BIG_CH,
        STAMP,
    )
    run("UPDATE users SET password_hash = 'scrypt$admin' WHERE id = 1")
    run("UPDATE state_versions SET version = 7 WHERE name = 'wishlist'")
    run(
        "INSERT INTO channels (id, ref, telegram_id, name, status, enabled, silent_after_hours, "
        "created_at) VALUES (5, '@loja', ?, 'Loja', 'active', 1, 12, ?)",
        BIG_CH,
        STAMP,
    )
    run(
        "INSERT INTO wishes (id, name, required_terms, excluded_terms, max_price_cents, enabled, "
        "created_at, updated_at, user_id) VALUES (9, 'SSD', '[\"ssd\"]', '[]', 30000, 1, ?, ?, 2)",
        STAMP,
        STAMP,
    )
    for mid in (1, 2, 3):
        run(
            "INSERT INTO messages (channel_id, message_id, date, received_at, text, links, "
            "has_photo, source, processed_at) VALUES (?, ?, ?, ?, ?, '[\"https://x.test/a\"]', "
            "?, 'live', ?)",
            BIG_CH,
            mid,
            STAMP,
            "2026-03-01T12:00:02.000000Z",
            "SSD 1TB R$ 299,90" + ("\x00" if mid == 3 else ""),
            mid % 2,
            STAMP if mid == 1 else None,
        )
    run(
        "INSERT INTO message_versions (channel_id, message_id, version, edited_at, text, links, "
        "sold_out_hint) VALUES (?, 1, 1, ?, 'SSD esgotado', '[]', 1)",
        BIG_CH,
        STAMP,
    )
    run("INSERT INTO ingestion_cursors VALUES (?, 3, ?)", BIG_CH, STAMP)
    run("INSERT INTO collector_heartbeat VALUES (1, ?, 'connected', NULL, 3, 1)", STAMP)
    run(
        "INSERT INTO alerts (id, wish_id, channel_id, message_id, price_cents, price_unknown, "
        "dedup_key, status, attempts, created_at, latency_telegram_ms, latency_internal_ms, kind, "
        "over_max) VALUES (4, 9, ?, 1, 29990, 0, 'wp:9:29990 wt:9:abc', 'sent', 1, ?, 800, 40, "
        "'offer', 1)",
        BIG_CH,
        STAMP,
    )
    for rule in ("origin", "wish_price"):
        run("INSERT INTO alert_suppressions VALUES (?, 2, 9, ?, 4, ?)", BIG_CH, rule, STAMP)
    run("INSERT INTO notifier_state VALUES (1, 'ok', NULL, ?, ?)", BIG_CH, STAMP)
    run(
        "INSERT INTO push_subscriptions (id, user_id, endpoint, p256dh, auth, created_at) "
        "VALUES (3, 2, 'https://fcm.googleapis.com/fcm/send/1', 'k', 'a', ?)",
        STAMP,
    )
    offers: list[tuple[int, str | None, str | None, str]] = [
        (1, '["CUP10", "CUP20"]', "https://x.test/p1", "coupon"),
        (2, "not json", "https://x.test/p2", "coupon"),
        (3, None, LONG_LINK, "product"),
    ]
    for mid, coupons, link, kind in offers:
        run(
            "INSERT INTO offers (id, channel_id, message_id, posted_at, title, price_cents, store, "
            "main_link, has_photo, text, norm_text, sold_out, deleted, updated_at, comparable, "
            "kind, coupons, coupon_tiers) VALUES (?, ?, ?, ?, 'SSD 1TB', 29990, 'amazon', ?, 1, "
            "'SSD 1TB R$ 299,90', 'ssd 1tb r$ 299,90', 0, ?, ?, 1, ?, ?, '[[\"10%\", 4000, null, "
            '["CUP10"]]]\')',
            mid,
            BIG_CH,
            mid,
            STAMP,
            link,
            1 if mid == 2 else 0,
            STAMP,
            kind,
            coupons,
        )
    run("INSERT INTO offer_matches VALUES (9, ?, 1, 29990, ?, 'live', ?)", BIG_CH, STAMP, STAMP)
    run("INSERT INTO retro_runs VALUES (9, 'abc', 'done', ?, ?, NULL)", STAMP, STAMP)
    for n, url in enumerate(("https://x.test/p1", LONG_LINK), start=1):
        run(
            "INSERT INTO product_links (id, url, store, product_id, status, created_at, "
            "offer_posted_at, host, page_price_cents) VALUES (?, ?, 'amazon', 'B0X', 'done', ?, ?, "
            "'x.test', 29990)",
            n,
            url,
            STAMP,
            STAMP,
        )
    run("INSERT INTO link_enrich_state VALUES (1, ?, 1, 2, 3, 4)", STAMP)
    run("INSERT INTO post_images VALUES (?, 1, 'https://cdn.test/a.jpg', ?)", BIG_CH, STAMP)
    run("INSERT INTO offer_codes VALUES (?, 3, 'U34G4C')", BIG_CH)
    conn.commit()


@pytest.fixture
def sqlite_db(tmp_path: Path) -> Path:
    path = tmp_path / "old.db"
    conn = connect(path)
    apply_migrations(conn, MIGRATION_PACKAGES)
    _seed(conn)
    conn.close()
    return path


def _scalar(engine: Engine, sql: str) -> object:
    with engine.connect() as conn:
        return conn.execute(text(sql)).scalar_one()


def test_copy_moves_every_table_and_verifies_it(sqlite_db: Path, pg_engine: Engine) -> None:
    report = migrate_data(sqlite_db, pg_engine)
    by_name = {t.name: t for t in report.tables}
    assert set(by_name) == {spec.table.name for spec in PLAN}
    assert by_name["messages"].copied_rows == 3
    assert by_name["offers"].copied_rows == 3
    assert by_name["product_links"].source_rows == 2
    assert by_name["product_links"].copied_rows == 1  # the one with an unindexable URL is left out
    assert _scalar(pg_engine, "SELECT count(*) FROM users") == 2
    assert _scalar(pg_engine, "SELECT password_hash FROM users WHERE id = 1") == "scrypt$admin"
    assert _scalar(pg_engine, "SELECT version FROM state_versions WHERE name = 'wishlist'") == 7


def test_the_copy_leaves_fresh_planner_statistics(sqlite_db: Path, pg_engine: Engine) -> None:
    migrate_data(sqlite_db, pg_engine)
    assert _scalar(pg_engine, "SELECT reltuples FROM pg_class WHERE relname = 'offers'") == 3


def test_values_are_converted(sqlite_db: Path, pg_engine: Engine) -> None:
    migrate_data(sqlite_db, pg_engine)
    assert _scalar(pg_engine, "SELECT telegram_chat_id FROM users WHERE id = 2") == BIG_CH
    assert _scalar(pg_engine, "SELECT created_at FROM users WHERE id = 2") == datetime(
        2026, 3, 1, 12, 0, 0, 123456, tzinfo=UTC
    )
    assert _scalar(pg_engine, "SELECT has_photo FROM messages WHERE message_id = 1") is True
    assert _scalar(pg_engine, "SELECT has_photo FROM messages WHERE message_id = 2") is False
    assert _scalar(pg_engine, "SELECT over_max FROM alerts WHERE id = 4") is True
    assert _scalar(pg_engine, "SELECT coupons FROM offers WHERE message_id = 1") == [
        "CUP10",
        "CUP20",
    ]
    assert _scalar(pg_engine, "SELECT coupons FROM offers WHERE message_id = 2") is None
    assert _scalar(pg_engine, "SELECT main_link FROM offers WHERE message_id = 3") is None
    assert (
        _scalar(pg_engine, "SELECT main_link FROM offers WHERE message_id = 1")
        == "https://x.test/p1"
    )
    assert (
        _scalar(pg_engine, "SELECT text FROM messages WHERE message_id = 3") == "SSD 1TB R$ 299,90"
    )
    assert _scalar(pg_engine, "SELECT search IS NOT NULL FROM offers WHERE message_id = 1") is True


def test_report_notes_what_was_changed(sqlite_db: Path, pg_engine: Engine) -> None:
    notes = migrate_data(sqlite_db, pg_engine).notes
    assert notes.coupons_invalid_json == 1
    assert notes.links_too_long_nulled == 1
    assert notes.product_links_too_long_skipped == 1
    assert notes.nul_bytes_removed >= 1


def test_sequences_continue_after_the_copied_ids(sqlite_db: Path, pg_engine: Engine) -> None:
    migrate_data(sqlite_db, pg_engine)
    with pg_engine.begin() as conn:
        user = conn.execute(
            text(
                "INSERT INTO users (username, password_hash, role, created_at) "
                "VALUES ('bia', 'x', 'user', now()) RETURNING id"
            )
        ).scalar_one()
        alert = conn.execute(
            text(
                "INSERT INTO alerts (wish_id, channel_id, message_id, price_unknown, dedup_key, "
                "status, attempts, created_at, latency_telegram_ms, latency_internal_ms) VALUES "
                "(9, 1, 1, false, 'k', 'sent', 1, now(), 1, 1) RETURNING id"
            )
        ).scalar_one()
        offer = conn.execute(
            text(
                "INSERT INTO offers (channel_id, message_id, posted_at, title, has_photo, "
                "sold_out, deleted, updated_at) VALUES (1, 99, now(), 't', false, false, false, "
                "now()) RETURNING id"
            )
        ).scalar_one()
    assert (user, alert, offer) == (3, 5, 4)


def test_suppressions_keep_their_order(sqlite_db: Path, pg_engine: Engine) -> None:
    migrate_data(sqlite_db, pg_engine)
    with pg_engine.connect() as conn:
        rules = (
            conn.execute(text("SELECT rule FROM alert_suppressions ORDER BY id")).scalars().all()
        )
    assert rules == ["origin", "wish_price"]


def test_the_sqlite_file_is_left_untouched(sqlite_db: Path, pg_engine: Engine) -> None:
    before = sqlite_db.read_bytes()
    migrate_data(sqlite_db, pg_engine)
    assert sqlite_db.read_bytes() == before


def test_a_target_with_data_is_refused_unless_forced(sqlite_db: Path, pg_engine: Engine) -> None:
    migrate_data(sqlite_db, pg_engine)
    with pytest.raises(MigrateDataError, match="force-truncate"):
        migrate_data(sqlite_db, pg_engine)
    assert _scalar(pg_engine, "SELECT count(*) FROM messages") == 3  # nothing was touched
    migrate_data(sqlite_db, pg_engine, force_truncate=True)
    assert _scalar(pg_engine, "SELECT count(*) FROM messages") == 3
    assert _scalar(pg_engine, "SELECT count(*) FROM users") == 2


def test_a_failure_rolls_everything_back(sqlite_db: Path, pg_engine: Engine) -> None:
    with pg_engine.begin() as conn:  # a Postgres-only rule the data breaks, late in the copy
        conn.execute(text("ALTER TABLE offers ADD CONSTRAINT boom CHECK (price_cents < 100)"))
    with pytest.raises(Exception, match="boom"):
        migrate_data(sqlite_db, pg_engine)
    assert _scalar(pg_engine, "SELECT count(*) FROM messages") == 0
    assert _scalar(pg_engine, "SELECT count(*) FROM users") == 1  # the seeded admin only


def test_usernames_that_collide_ignoring_case_abort(sqlite_db: Path, pg_engine: Engine) -> None:
    conn = sqlite3.connect(sqlite_db)
    conn.execute(
        "INSERT INTO users (id, username, password_hash, role, enabled, created_at) "
        "VALUES (8, 'ÉRICA', 'x', 'user', 1, ?)",
        (STAMP,),
    )
    conn.execute(
        "INSERT INTO users (id, username, password_hash, role, enabled, created_at) "
        "VALUES (9, 'érica', 'x', 'user', 1, ?)",
        (STAMP,),
    )
    conn.commit()
    conn.close()
    with pytest.raises(MigrateDataError, match="collide"):
        migrate_data(sqlite_db, pg_engine)


def test_a_missing_source_is_reported(tmp_path: Path, pg_engine: Engine) -> None:
    with pytest.raises(MigrateDataError, match="not found"):
        migrate_data(tmp_path / "nope.db", pg_engine)


def test_the_cli_runs_the_copy_and_prints_the_verification(
    sqlite_db: Path,
    pg_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_engine.url.render_as_string(hide_password=False))
    assert cli_main(["migrate-data", "--from", str(sqlite_db)]) == 0
    out = capsys.readouterr().out
    assert "verified:" in out and "messages: 3 rows" in out
    assert pg_engine.url.render_as_string(hide_password=False) not in out


def test_the_cli_needs_database_url(
    sqlite_db: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert cli_main(["migrate-data", "--from", str(sqlite_db)]) == 2
    assert "DATABASE_URL" in capsys.readouterr().err


def test_a_target_whose_admin_was_seeded_by_migrate_still_counts_as_empty(
    sqlite_db: Path, pg_engine: Engine
) -> None:
    with pg_engine.begin() as conn:  # what `velkgram migrate` does with WEB_PASSWORD_HASH set
        conn.execute(
            text(
                "UPDATE users SET password_hash = 'scrypt$new', telegram_chat_id = 42 WHERE id = 1"
            )
        )
    migrate_data(sqlite_db, pg_engine)  # no --force-truncate needed
    assert _scalar(pg_engine, "SELECT password_hash FROM users WHERE id = 1") == "scrypt$admin"


def test_nul_in_a_coupon_code_does_not_abort_the_copy(sqlite_db: Path, pg_engine: Engine) -> None:
    conn = sqlite3.connect(sqlite_db)
    conn.execute("UPDATE offers SET coupons = ? WHERE id = 1", (json.dumps(["AB\u0000C"]),))
    conn.commit()
    conn.close()
    migrate_data(sqlite_db, pg_engine)
    assert _scalar(pg_engine, "SELECT coupons FROM offers WHERE message_id = 1") == ["ABC"]
