"""`/api/v1/wishes/{id}/product|matches|history`."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.apps.web_support import make_user_client
from tests.offers.web.test_product_page import _LIVE, _RETRO, _client, _db, _seed
from velkgram.apps.web.api_support import CSRF_HEADER, CSRF_VALUE
from velkgram.offers.domain.models import RetroStatus

CSRF = {CSRF_HEADER: CSRF_VALUE}


def test_the_product_summarises_the_wish_history(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _seed(tmp_path, [(1, 5, 25000, _LIVE), (2, 2, 20000, _RETRO)])
    body = client.get("/api/v1/wishes/1/product").json()
    assert body["wish"] == {"id": 1, "name": "SSD <b>1TB</b>", "max_price_cents": 30000}
    assert body["range"] == "90"
    assert body["stats"] == {"lowest_cents": 20000, "current_cents": 20000, "offer_count": 2}
    assert [p["price_cents"] for p in body["points"]] == [25000, 20000]
    assert [m["message_id"] for m in body["matches"]["items"]] == ["2", "1"]
    assert [m["source"] for m in body["matches"]["items"]] == ["retro", "live"]
    assert body["matches"]["items"][0]["matched_price_cents"] == 20000
    assert body["matches"]["next_cursor"] is None
    assert body["retro"] == {"status": "running"}
    assert body["chart_svg"].count("<svg") == 3  # the wish's alert price is drawn on it
    assert "SSD <b>" not in body["chart_svg"]  # nothing from the data lands unescaped


def test_the_range_limits_the_points_but_not_the_stats(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _seed(tmp_path, [(1, 60, 11100, _LIVE), (2, 3, 22200, _LIVE)])
    body = client.get("/api/v1/wishes/1/product", params={"range": "30"}).json()
    assert [p["price_cents"] for p in body["points"]] == [22200]
    assert body["stats"]["lowest_cents"] == 11100
    assert client.get("/api/v1/wishes/1/product", params={"range": "7"}).status_code == 400


def test_an_empty_history_has_empty_stats(tmp_path: Path) -> None:
    body = _client(tmp_path).get("/api/v1/wishes/1/product").json()
    assert body["points"] == [] and body["matches"]["items"] == []
    assert body["stats"]["current_cents"] is None and body["insight"]["verdict"] == "unknown"


def test_matches_paginate(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _seed(tmp_path, [(i, i, 10000 + i, _LIVE) for i in range(1, 8)])
    first = client.get("/api/v1/wishes/1/matches", params={"limit": 4}).json()
    second = client.get(
        "/api/v1/wishes/1/matches", params={"limit": 4, "cursor": first["next_cursor"]}
    ).json()
    assert len(first["items"]) == 4 and len(second["items"]) == 3
    assert second["next_cursor"] is None
    ids = [m["message_id"] for m in first["items"] + second["items"]]
    assert len(set(ids)) == 7


def test_the_history_reports_the_retro_run(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.get("/api/v1/wishes/1/history").json() == {"status": "running"}
    _seed(tmp_path, [], run=RetroStatus.failed)
    assert client.get("/api/v1/wishes/1/history").json() == {"status": "failed"}


def test_retry_drops_the_run_so_the_collector_reruns_it(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _seed(tmp_path, [], run=RetroStatus.failed)
    r = client.post("/api/v1/wishes/1/history/retry", headers=CSRF)
    assert r.status_code == 202 and r.json() == {"status": "running"}
    assert _db(tmp_path, "SELECT count(*) FROM retro_runs") == [(0,)]


def test_retry_needs_the_csrf_header(tmp_path: Path) -> None:
    r = _client(tmp_path).post("/api/v1/wishes/1/history/retry")
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf"


PATHS = ("/product", "/matches", "/history")


@pytest.fixture
def two_users(tmp_path: Path) -> tuple[TestClient, TestClient]:
    admin = _client(tmp_path)  # the admin owns wish 1
    return admin, make_user_client(tmp_path, "ana")


@pytest.mark.parametrize("suffix", PATHS)
def test_the_owner_reads_the_wish(suffix: str, two_users: tuple[TestClient, TestClient]) -> None:
    admin, _ = two_users
    assert admin.get(f"/api/v1/wishes/1{suffix}").status_code == 200


@pytest.mark.parametrize("suffix", PATHS)
def test_someone_elses_wish_looks_like_one_that_does_not_exist(
    suffix: str, two_users: tuple[TestClient, TestClient]
) -> None:
    _, ana = two_users
    r = ana.get(f"/api/v1/wishes/1{suffix}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_someone_else_cannot_retry_nor_find_a_missing_wish(
    two_users: tuple[TestClient, TestClient],
) -> None:
    admin, ana = two_users
    assert ana.post("/api/v1/wishes/1/history/retry", headers=CSRF).status_code == 404
    for bad in ("999", "abc", str(2**64)):
        assert admin.get(f"/api/v1/wishes/{bad}/product").status_code == 404


def test_the_wish_history_needs_a_session(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert TestClient(client.app).get("/api/v1/wishes/1/product").status_code == 401
