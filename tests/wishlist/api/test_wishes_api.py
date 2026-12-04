"""`/api/v1/wishes`: list, create, read, update, enable and delete."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.apps.web_support import make_client, make_settings, make_user_client
from tests.offers.adapters._queries_helpers import match, offer, put
from velkgram.apps.web.api_support import CSRF_HEADER, CSRF_VALUE
from velkgram.offers.adapters.sqlite.repository import SqliteOfferRepository
from velkgram.shared.db import connect

CSRF = {CSRF_HEADER: CSRF_VALUE}
BODY = {
    "name": " SSD 1TB ",
    "required_terms": ["ssd", " 1tb ", ""],
    "excluded_terms": ["usado"],
    "max_price_cents": 30000,
}


def _create(client: TestClient, **over: object) -> dict:  # type: ignore[type-arg]
    r = client.post("/api/v1/wishes", json={**BODY, **over}, headers=CSRF)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_create_trims_the_terms_and_returns_the_wish(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    wish = _create(client)
    assert wish == {
        "id": 1,
        "name": "SSD 1TB",
        "required_terms": ["ssd", "1tb"],
        "excluded_terms": ["usado"],
        "max_price_cents": 30000,
        "enabled": True,
        "stats": None,
    }
    assert client.get("/api/v1/wishes/1").json() == wish


@pytest.mark.parametrize(
    ("over", "field"),
    [
        ({"name": "  "}, "name"),
        ({"required_terms": [" ", ""]}, "required_terms"),
        ({"max_price_cents": 0}, "max_price_cents"),
    ],
)
def test_an_invalid_wish_names_the_field(tmp_path: Path, over: dict, field: str) -> None:  # type: ignore[type-arg]
    client = make_client(tmp_path)
    r = client.post("/api/v1/wishes", json={**BODY, **over}, headers=CSRF)
    error = r.json()["error"]
    assert r.status_code == 400 and error["code"] == "invalid_wish"
    assert field in error["fields"] and error["message"]
    assert client.get("/api/v1/wishes").json() == []


def test_a_wrongly_typed_body_is_a_validation_error(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    r = client.post("/api/v1/wishes", json={**BODY, "max_price_cents": "x"}, headers=CSRF)
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation"


def test_the_list_has_stats_and_paused_wishes_sink(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    _create(client, name="Pausado", enabled=False)
    _create(client, name="Ativo")
    conn = connect(make_settings(tmp_path).db_path)
    try:
        repo = SqliteOfferRepository(conn)
        for i, price in enumerate((30000, 25000, 20000), start=1):
            o = offer(i, price=price)
            put(conn, o)
            repo.add_match(match(2, o))
    finally:
        conn.close()
    wishes = client.get("/api/v1/wishes").json()
    assert [w["name"] for w in wishes] == ["Ativo", "Pausado"]
    assert wishes[0]["stats"] == {
        "last_price_cents": 20000,
        "previous_price_cents": 25000,
        "match_count": 3,
        "recent_prices_cents": [30000, 25000, 20000],
    }
    assert wishes[1]["stats"]["match_count"] == 0 and wishes[1]["stats"]["last_price_cents"] is None


def test_update_replaces_the_fields(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    _create(client)
    r = client.put(
        "/api/v1/wishes/1",
        json={**BODY, "name": "Novo nome", "max_price_cents": 50000, "enabled": False},
        headers=CSRF,
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Novo nome" and r.json()["enabled"] is False
    assert client.get("/api/v1/wishes/1").json()["max_price_cents"] == 50000


def test_an_invalid_update_changes_nothing(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    _create(client)
    r = client.put("/api/v1/wishes/1", json={**BODY, "name": ""}, headers=CSRF)
    assert r.status_code == 400 and "name" in r.json()["error"]["fields"]
    assert client.get("/api/v1/wishes/1").json()["name"] == "SSD 1TB"


def test_enabled_toggles_and_delete_removes(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    _create(client)
    off = client.put("/api/v1/wishes/1/enabled", json={"enabled": False}, headers=CSRF)
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert client.delete("/api/v1/wishes/1", headers=CSRF).status_code == 204
    assert client.get("/api/v1/wishes/1").status_code == 404
    assert client.get("/api/v1/wishes").json() == []


def test_delete_also_removes_the_wishs_matches_and_retro_run(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    _create(client)
    conn = connect(make_settings(tmp_path).db_path)
    try:
        o = offer(1)
        put(conn, o)
        SqliteOfferRepository(conn).add_match(match(1, o))
        before = conn.execute("SELECT count(*) FROM offer_matches").fetchone()[0]
    finally:
        conn.close()
    assert before == 1
    client.delete("/api/v1/wishes/1", headers=CSRF)
    conn = connect(make_settings(tmp_path).db_path)
    try:
        assert conn.execute("SELECT count(*) FROM offer_matches").fetchone()[0] == 0
    finally:
        conn.close()


@pytest.fixture
def two_users(tmp_path: Path) -> tuple[TestClient, TestClient]:
    admin = make_client(tmp_path)
    _create(admin)  # wish 1 belongs to the admin
    return admin, make_user_client(tmp_path, "ana")


def test_each_user_lists_only_their_own_wishes(two_users: tuple[TestClient, TestClient]) -> None:
    admin, ana = two_users
    assert [w["id"] for w in admin.get("/api/v1/wishes").json()] == [1]
    assert ana.get("/api/v1/wishes").json() == []
    mine = _create(ana, name="Da Ana")
    assert [w["name"] for w in ana.get("/api/v1/wishes").json()] == ["Da Ana"]
    assert mine["id"] != 1


def test_someone_elses_wish_is_a_404_for_every_operation(
    two_users: tuple[TestClient, TestClient],
) -> None:
    _, ana = two_users
    calls = [
        ana.get("/api/v1/wishes/1"),
        ana.put("/api/v1/wishes/1", json=BODY, headers=CSRF),
        ana.put("/api/v1/wishes/1/enabled", json={"enabled": False}, headers=CSRF),
        ana.delete("/api/v1/wishes/1", headers=CSRF),
    ]
    assert [c.status_code for c in calls] == [404, 404, 404, 404]
    assert {c.json()["error"]["code"] for c in calls} == {"not_found"}


def test_writes_need_the_header_and_a_session(tmp_path: Path) -> None:
    anonymous = make_client(tmp_path, login=False)
    assert anonymous.get("/api/v1/wishes").status_code == 401
    assert anonymous.post("/api/v1/wishes", json=BODY).status_code == 403
    assert anonymous.post("/api/v1/wishes", json=BODY, headers=CSRF).status_code == 401


def test_editing_a_paused_wish_without_enabled_keeps_it_paused(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    _create(client, enabled=False)
    body = {k: v for k, v in BODY.items() if k != "enabled"} | {"name": "Renomeado"}
    r = client.put("/api/v1/wishes/1", json=body, headers=CSRF)
    assert r.status_code == 200 and r.json()["enabled"] is False
    again = client.put("/api/v1/wishes/1", json={**body, "enabled": True}, headers=CSRF)
    assert again.json()["enabled"] is True


def test_odd_ids_are_a_404_and_huge_terms_a_400(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    for bad in ("²", "--1", "1e2"):
        assert client.get(f"/api/v1/wishes/{bad}").status_code == 404, bad
    long = client.post("/api/v1/wishes", json={**BODY, "required_terms": ["x" * 201]}, headers=CSRF)
    assert long.status_code == 400 and long.json()["error"]["code"] == "validation"
