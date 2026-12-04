"""The apps on Postgres: collector end to end, web pages, the CLI and the healthcheck."""

from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.apps.test_collector_assembly import LIVE_COLLECTORS, RES, _nosleep
from tests.apps.web_support import CSRF, PASSWORD, FakeTestSender, api_login
from tests.fakes.clock import FakeClock
from tests.fakes.messages import NOW, msg
from tests.fakes.notifier import FakeNotifier
from tests.fakes.telegram import FakeTelegramGateway
from velkgram.apps.cli import main as cli_main
from velkgram.apps.collector.collector import Collector
from velkgram.apps.healthcheck import main as healthcheck_main
from velkgram.apps.storage import channel_repo, message_repo, wish_repo
from velkgram.apps.web.auth import hash_password
from velkgram.apps.web.main import create_app
from velkgram.channels import ChannelCommands
from velkgram.ingestion import Heartbeat
from velkgram.shared.adapters.bus_memory import MemoryBus
from velkgram.shared.config import Settings
from velkgram.wishlist import WishCommands

CH = -1001234567890


def _url(engine: Engine) -> str:
    return engine.url.render_as_string(hide_password=False)


def _count(engine: Engine, table: str, where: str = "true") -> int:
    with engine.connect() as conn:
        return int(conn.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar_one())


async def test_collector_end_to_end_message_to_alert_and_offer(pg_engine: Engine) -> None:
    clock = FakeClock(NOW)
    notifier = FakeNotifier()
    bus = MemoryBus()
    collector = Collector(
        pg_engine, FakeTelegramGateway({}, dict(RES)), notifier, clock, bus, _nosleep
    )
    LIVE_COLLECTORS.append(collector)
    ChannelCommands(channel_repo(pg_engine), clock).add("@loja")
    WishCommands(wish_repo(pg_engine)).create("Teclado", ("teclado",), (), 50000)
    await collector.start()
    await collector.ingestor.on_new(msg(1, CH, "Teclado mecanico R$ 200"))
    await bus.drain()
    await collector.evaluator.wait_idle()
    await collector.wait_idle()
    assert _count(pg_engine, "alerts", "status = 'sent'") == 1
    assert notifier.sent[0].wish_name == "Teclado"
    assert _count(pg_engine, "messages") == 1
    assert _count(pg_engine, "offers") == 1
    assert _count(pg_engine, "offer_matches") == 1
    beat = message_repo(pg_engine, clock).read_heartbeat()
    assert beat is None or beat.connection_state in ("connected", "reconnecting")


async def test_a_second_pending_channel_with_the_same_id_is_marked_not_crashing(
    pg_engine: Engine,
) -> None:
    clock = FakeClock(NOW)
    gateway = FakeTelegramGateway({}, {"@canal_a": RES["@loja"], "@canal_b": RES["@loja"]})
    bus = MemoryBus()
    collector = Collector(pg_engine, gateway, FakeNotifier(), clock, bus, _nosleep)
    LIVE_COLLECTORS.append(collector)
    commands = ChannelCommands(channel_repo(pg_engine), clock)
    commands.add("@canal_a")
    commands.add("@canal_b")
    await collector.start()  # both resolve to one telegram id: the unique key rejects the second
    statuses = sorted(c.status.value for c in channel_repo(pg_engine).list_all())
    assert statuses == ["active", "error"]


@pytest.fixture
def web(pg_engine: Engine, tmp_path: Path) -> TestClient:
    settings = Settings(
        db_path=tmp_path / "unused.db",
        database_url=_url(pg_engine),
        web_password_hash=hash_password(PASSWORD),
        web_secret_key="test-secret-key",
    )
    client = TestClient(create_app(settings, tester=FakeTestSender()), follow_redirects=False)
    assert api_login(client, "admin", PASSWORD).status_code == 200
    return client


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/me",
        "/api/v1/offers",
        "/api/v1/offers?q=teclado",
        "/api/v1/offers/filters",
        "/api/v1/coupons",
        "/api/v1/alerts",
        "/api/v1/wishes",
        "/api/v1/channels",
        "/api/v1/system/ingestion",
        "/api/v1/users",
    ],
)
def test_api_reads_work_on_postgres(web: TestClient, path: str) -> None:
    assert web.get(path).status_code == 200


def test_api_wish_flow_on_postgres(web: TestClient, pg_engine: Engine) -> None:
    created = web.post(
        "/api/v1/wishes",
        json={
            "name": "SSD",
            "required_terms": ["ssd"],
            "excluded_terms": [],
            "max_price_cents": 30000,
            "enabled": True,
        },
        headers=CSRF,
    )
    assert created.status_code == 201
    assert _count(pg_engine, "wishes", "name = 'SSD'") == 1
    with pg_engine.connect() as conn:
        version = conn.execute(
            text("SELECT version FROM state_versions WHERE name = 'wishlist'")
        ).scalar_one()
    assert version >= 1
    listed = web.get("/api/v1/wishes")
    assert listed.status_code == 200 and "SSD" in listed.text


def test_login_rejects_a_wrong_password_on_postgres(web: TestClient) -> None:
    other = TestClient(web.app, follow_redirects=False)
    assert api_login(other, "admin", "wrong").status_code == 401


def test_cli_migrate_creates_the_schema_on_postgres(
    pg_engine: Engine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", _url(pg_engine))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "unused.db"))
    assert cli_main(["migrate"]) == 0  # the schema is already there: idempotent
    assert _count(pg_engine, "users", "username = 'admin'") == 1


def test_healthcheck_reads_the_postgres_heartbeat(
    pg_engine: Engine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from datetime import UTC, datetime

    monkeypatch.setenv("DATABASE_URL", _url(pg_engine))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "unused.db"))
    assert healthcheck_main() == 1  # no heartbeat yet
    clock = FakeClock(datetime.now(UTC))
    message_repo(pg_engine, clock).write_heartbeat(
        Heartbeat(clock.now() - timedelta(seconds=5), "connected", None, 1, 0)
    )
    assert healthcheck_main() == 0


def test_healthcheck_is_unhealthy_when_postgres_is_unreachable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/none")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "unused.db"))
    assert healthcheck_main() == 1


def _web_settings(url: str, tmp_path: Path) -> Settings:
    return Settings(
        db_path=tmp_path / "unused.db",
        database_url=url,
        web_password_hash=hash_password(PASSWORD),
        web_secret_key="test-secret-key",
    )


def test_the_web_app_starts_on_an_unmigrated_postgres(pg_engine: Engine, tmp_path: Path) -> None:
    empty = pg_engine.url.set(database="postgres").render_as_string(hide_password=False)
    create_app(_web_settings(empty, tmp_path), tester=FakeTestSender())  # seed skipped, no crash


def test_the_web_app_starts_while_postgres_is_unreachable(tmp_path: Path) -> None:
    url = "postgresql+psycopg://u:p@127.0.0.1:1/none?connect_timeout=1"
    create_app(_web_settings(url, tmp_path), tester=FakeTestSender())


def test_a_real_sql_error_is_not_mistaken_for_an_unmigrated_database() -> None:
    from sqlalchemy.exc import ProgrammingError

    from velkgram.apps.storage import is_storage_unavailable

    assert not is_storage_unavailable(ProgrammingError("select", {}, Exception("syntax")))
    assert not is_storage_unavailable(ValueError("nope"))


def test_shutdown_disposes_the_postgres_pool(web: TestClient) -> None:
    engine = web.app.state.engine  # type: ignore[attr-defined]
    with web:  # runs the lifespan: startup, then shutdown on exit
        assert web.get("/api/v1/me").status_code == 200
    assert engine.pool.checkedin() == 0
