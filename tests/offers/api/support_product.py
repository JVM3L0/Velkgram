from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from tests.apps.web_support import make_client, make_settings
from tests.fakes.clock import FakeClock
from tests.offers.adapters._queries_helpers import match, offer, put
from velkgram.offers.adapters.sqlite.repository import SqliteOfferRepository
from velkgram.offers.domain.models import MatchSource, RetroRun, RetroStatus
from velkgram.shared.db import connect

NOW = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)


def _client(tmp_path: Path) -> TestClient:
    client = make_client(tmp_path, clock=FakeClock(NOW))
    response = client.post(
        "/api/v1/wishes",
        json={
            "name": "SSD <b>1TB</b>",
            "required_terms": ["ssd"],
            "excluded_terms": ["usado"],
            "max_price_cents": 30000,
            "enabled": True,
        },
        headers={"X-Requested-With": "velkgram"},
    )
    assert response.status_code == 201
    return client


def _seed(
    tmp_path: Path,
    rows: list[tuple[int, int, int | None, MatchSource]],
    run: RetroStatus | None = None,
) -> None:
    """Rows are (message_id, days_ago, price_cents, source) matched to wish 1."""
    conn = connect(make_settings(tmp_path).db_path)
    try:
        repo = SqliteOfferRepository(conn)
        for mid, days_ago, price, source in rows:
            o = offer(mid, at=NOW - timedelta(days=days_ago), price=price, title=f"SSD {mid}")
            put(conn, o)
            repo.add_match(match(1, o, source))
        if run is not None:
            repo.save_retro_run(
                RetroRun(1, "fp", run, NOW, None if run is RetroStatus.running else NOW, None)
            )
    finally:
        conn.close()


def _db(tmp_path: Path, sql: str) -> list[tuple[object, ...]]:
    conn = connect(make_settings(tmp_path).db_path)
    try:
        return [tuple(r) for r in conn.execute(sql).fetchall()]
    finally:
        conn.close()


_LIVE = MatchSource.live
_RETRO = MatchSource.retro
