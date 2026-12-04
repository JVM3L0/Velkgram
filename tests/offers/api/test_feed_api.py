"""`GET /api/v1/offers`, `/offers/new` and `/offers/filters`."""

from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from tests.apps.web_support import make_client
from tests.fakes.clock import FakeClock
from tests.offers.adapters._queries_helpers import T0, offer, put
from velkgram.offers.domain.models import Offer
from velkgram.shared.db import connect

AOC = 'Monitor Gamer Curvo Aoc Gaming U34g4c 34" Wqhd 180Hz'
BIG_CHANNEL = -9007199254740993  # above 2^53: a JSON number would round it


def _client(tmp_path: Path, *offers: Offer, login: bool = True) -> TestClient:
    client = make_client(tmp_path, login=login, clock=FakeClock(T0 + timedelta(days=1)))
    conn = connect(tmp_path / "web.db")
    try:
        put(conn, *offers)
    finally:
        conn.close()
    return client


def _titles(body: dict) -> list[str]:  # type: ignore[type-arg]
    return [i["title"] for i in body["items"]]


def test_the_feed_needs_a_session(tmp_path: Path) -> None:
    r = _client(tmp_path, login=False).get("/api/v1/offers")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"


def test_the_feed_lists_cards_newest_first_with_string_ids(tmp_path: Path) -> None:
    client = _client(tmp_path, offer(1, title="Antigo"), offer(2, title="Recente"))
    body = client.get("/api/v1/offers").json()
    assert _titles(body) == ["Recente", "Antigo"]
    first = body["items"][0]
    assert (first["channel_id"], first["message_id"]) == ("1", "2")
    assert first["price_cents"] == 29990 and first["store"] == "amazon"
    assert first["store_name"] == "Amazon" and first["kind"] == "product"
    assert first["link"] == "https://x.test/p"
    assert body["next_cursor"] is None and body["newest_cursor"]


def test_telegram_ids_above_2_53_survive_as_strings(tmp_path: Path) -> None:
    client = _client(tmp_path, offer(7, channel_id=BIG_CHANNEL, title="Grande"))
    item = client.get("/api/v1/offers").json()["items"][0]
    assert item["channel_id"] == str(BIG_CHANNEL) and item["message_id"] == "7"


def test_the_feed_filters(tmp_path: Path) -> None:
    client = _client(
        tmp_path,
        offer(1, title="Teclado", price=10000, store="kabum", text="teclado"),
        offer(2, title="Mouse", price=20000, store="amazon", text="mouse"),
        offer(3, title="Cabo", price=None, store="amazon", text="cabo"),
    )
    get = client.get
    assert _titles(get("/api/v1/offers", params={"store": "kabum"}).json()) == ["Teclado"]
    assert _titles(get("/api/v1/offers", params={"priced": "true"}).json()) == ["Mouse", "Teclado"]
    assert _titles(get("/api/v1/offers", params={"q": "mouse"}).json()) == ["Mouse"]
    assert _titles(get("/api/v1/offers", params={"min": 15000}).json()) == ["Mouse"]
    assert _titles(get("/api/v1/offers", params={"max": 15000}).json()) == ["Teclado"]


def test_pagination_walks_the_whole_feed_with_opaque_cursors(tmp_path: Path) -> None:
    client = _client(tmp_path, *[offer(i, title=f"Produto {i}") for i in range(1, 36)])
    first = client.get("/api/v1/offers", params={"limit": 20}).json()
    assert len(first["items"]) == 20 and first["next_cursor"]
    second = client.get(
        "/api/v1/offers", params={"limit": 20, "cursor": first["next_cursor"]}
    ).json()
    assert len(second["items"]) == 15 and second["next_cursor"] is None
    seen = _titles(first) + _titles(second)
    assert len(set(seen)) == 35


def test_a_big_id_round_trips_through_the_cursor(tmp_path: Path) -> None:
    client = _client(
        tmp_path, *[offer(i, channel_id=BIG_CHANNEL, title=f"P{i}") for i in range(1, 6)]
    )
    first = client.get("/api/v1/offers", params={"limit": 2}).json()
    second = client.get(
        "/api/v1/offers", params={"limit": 2, "cursor": first["next_cursor"]}
    ).json()
    assert _titles(first) == ["P5", "P4"] and _titles(second) == ["P3", "P2"]


def test_a_malformed_cursor_is_a_validation_error(tmp_path: Path) -> None:
    r = _client(tmp_path).get("/api/v1/offers", params={"cursor": "not-a-cursor"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "validation" and "cursor" in r.json()["error"]["fields"]


def test_the_page_size_is_capped(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.get("/api/v1/offers", params={"limit": 101}).status_code == 400
    assert client.get("/api/v1/offers", params={"limit": 0}).status_code == 400
    assert client.get("/api/v1/offers", params={"limit": 100}).status_code == 200


def test_a_card_lists_the_same_product_in_another_store(tmp_path: Path) -> None:
    client = _client(
        tmp_path,
        offer(1, title=AOC, store="amazon", price=150000),
        offer(2, title=AOC, store="kabum", price=139900),
    )
    items = {i["store"]: i for i in client.get("/api/v1/offers").json()["items"]}
    peer = items["amazon"]["peers"][0]
    assert (peer["store"], peer["price_cents"], peer["cheaper"]) == ("kabum", 139900, True)
    assert items["kabum"]["peers"][0]["cheaper"] is False


def test_the_new_count_follows_the_newest_cursor(tmp_path: Path) -> None:
    client = _client(tmp_path, offer(1), offer(2))
    cursor = client.get("/api/v1/offers").json()["newest_cursor"]
    assert client.get("/api/v1/offers/new", params={"since": cursor}).json() == {
        "count": 0,
        "capped": False,
    }
    conn = connect(tmp_path / "web.db")
    try:
        put(conn, offer(3, title="Chegou agora"))
    finally:
        conn.close()
    assert client.get("/api/v1/offers/new", params={"since": cursor}).json()["count"] == 1


def test_the_new_count_needs_a_valid_since(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.get("/api/v1/offers/new").status_code == 400
    r = client.get("/api/v1/offers/new", params={"since": "junk"})
    assert r.status_code == 400 and "since" in r.json()["error"]["fields"]


def test_an_empty_feed_still_gives_a_cursor_to_count_from(tmp_path: Path) -> None:
    body = _client(tmp_path).get("/api/v1/offers").json()
    assert body["items"] == [] and body["next_cursor"] is None and body["newest_cursor"]


def test_the_filter_options_list_stores_and_channels(tmp_path: Path) -> None:
    client = _client(tmp_path, offer(1, store="kabum"), offer(2, store="amazon"))
    body = client.get("/api/v1/offers/filters").json()
    assert body["stores"] == [
        {"key": "amazon", "name": "Amazon"},
        {"key": "kabum", "name": "KaBuM!"},
    ]
    assert body["channels"] == []  # no channel rows in this database


def test_an_empty_since_is_a_validation_error_not_a_crash(tmp_path: Path) -> None:
    client = _client(tmp_path)
    for path in ("/api/v1/offers/new", "/api/v1/coupons/new"):
        for params in ({"since": ""}, {}):
            r = client.get(path, params=params)
            assert r.status_code == 400, (path, params)
            assert (
                r.json()["error"]["code"] == "validation" and "since" in r.json()["error"]["fields"]
            )


def test_odd_digit_characters_are_not_ids(tmp_path: Path) -> None:
    client = _client(tmp_path, offer(1))
    for bad in ("--5", "²", "٣", "1e3", "+1", " 1"):
        assert client.get(f"/api/v1/offers/{bad}/1").status_code == 404, bad
        assert client.get(f"/api/v1/offers/1/{bad}").status_code == 404, bad
    assert client.get("/api/v1/offers", params={"channel": "²"}).status_code == 200


def test_only_the_first_page_carries_the_counting_cursor(tmp_path: Path) -> None:
    client = _client(tmp_path, *[offer(i, title=f"P{i}") for i in range(1, 6)])
    first = client.get("/api/v1/offers", params={"limit": 2}).json()
    assert first["newest_cursor"]
    later = client.get("/api/v1/offers", params={"limit": 2, "cursor": first["next_cursor"]}).json()
    assert later["newest_cursor"] is None
    coupons = client.get("/api/v1/coupons").json()
    assert coupons["newest_cursor"]


def test_a_cursor_with_an_impossible_timestamp_is_a_400(tmp_path: Path) -> None:
    import base64

    client = _client(tmp_path)
    for stamp in ("0001-01-01T00:00:00+14:00|1|1", "9999-12-31T23:59:59+00:00|1|1"):
        cursor = base64.urlsafe_b64encode(stamp.encode()).decode().rstrip("=")
        for path in ("/api/v1/offers", "/api/v1/coupons"):
            r = client.get(path, params={"cursor": cursor})
            assert r.status_code == 400 and r.json()["error"]["code"] == "validation"
        assert client.get("/api/v1/offers/new", params={"since": cursor}).status_code == 400


def test_an_oversized_search_is_refused(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.get("/api/v1/offers", params={"q": "x" * 201}).status_code == 400
    assert client.get("/api/v1/coupons", params={"q": "x" * 201}).status_code == 400


def test_a_price_filter_beyond_64_bits_is_a_400_not_a_crash(tmp_path: Path) -> None:
    client = _client(tmp_path)
    too_big = str(2**63)
    for url in (
        f"/api/v1/offers?min={too_big}",
        f"/api/v1/offers?max={too_big}",
        f"/api/v1/offers/new?since=x&min={too_big}",
    ):
        assert client.get(url).status_code == 400
