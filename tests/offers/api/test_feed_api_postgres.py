"""The feed endpoint on Postgres: statements per request do not grow with the page."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import Engine, event

from tests.apps.web_support import PASSWORD, FakeTestSender
from tests.offers.adapters._queries_helpers import offer
from velkgram.apps.storage import offer_repo
from velkgram.apps.web.auth import hash_password
from velkgram.apps.web.main import create_app
from velkgram.shared.config import Settings

AOC = 'Monitor Gamer Curvo Aoc Gaming U34g4c 34" Wqhd 180Hz'


def _client(pg_engine: Engine, tmp_path: Path) -> TestClient:
    settings = Settings(
        db_path=tmp_path / "unused.db",
        database_url=pg_engine.url.render_as_string(hide_password=False),
        web_password_hash=hash_password(PASSWORD),
        web_secret_key="test-secret-key",
    )
    client = TestClient(create_app(settings, tester=FakeTestSender()), follow_redirects=False)
    assert (
        client.post("/login", data={"username": "admin", "password": PASSWORD}).status_code == 303
    )
    return client


def _statements(client: TestClient, path: str, **params: object) -> tuple[int, list[str]]:
    engine: Engine = client.app.state.engine  # type: ignore[attr-defined]
    seen: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):  # type: ignore[no-untyped-def]
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get(path, params=params)  # type: ignore[arg-type]
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert response.status_code == 200
    return len(response.json()["items"]), seen


def test_the_statement_count_does_not_grow_with_the_page(pg_engine: Engine, tmp_path: Path) -> None:
    repo = offer_repo(pg_engine)
    for i in range(1, 41):
        store = ("amazon", "kabum", "magalu")[i % 3]
        repo.upsert(offer(i, title=AOC if i % 2 else f"Produto {i}", store=store, price=100000 + i))
    client = _client(pg_engine, tmp_path)
    small, few = _statements(client, "/api/v1/offers", limit=3)
    large, many = _statements(client, "/api/v1/offers", limit=30)
    assert (small, large) == (3, 30)
    assert len(many) == len(few) and len(many) <= 15, many
