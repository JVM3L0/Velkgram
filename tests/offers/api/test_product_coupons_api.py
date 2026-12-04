"""`GET /api/v1/offers/{channel}/{message}` and `/api/v1/coupons*`."""

from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from tests.offers.adapters._queries_helpers import offer
from tests.offers.api.support_coupons import NOW, _client, _coupon, _product
from velkgram.offers.domain.models import CouponTier

AOC = 'Monitor Gamer Curvo Aoc Gaming U34g4c 34" Wqhd 180Hz'


def _history(tmp_path: Path) -> TestClient:
    return _client(
        tmp_path,
        offer(1, title=AOC, store="amazon", price=150000, at=NOW - timedelta(days=10)),
        offer(2, title=AOC, store="kabum", price=144400, at=NOW - timedelta(days=5)),
        offer(3, title=AOC, store="amazon", price=139900, at=NOW - timedelta(days=1)),
        offer(4, title="Camiseta Dry Fit Preta", store="amazon", price=5000),
    )


# --- the product page --------------------------------------------------------------------------


def test_the_product_needs_a_session(tmp_path: Path) -> None:
    client = _history(tmp_path)
    anonymous = TestClient(client.app)
    assert anonymous.get("/api/v1/offers/1/3").status_code == 401


def test_the_product_gathers_the_stores_the_series_and_the_stats(tmp_path: Path) -> None:
    body = _history(tmp_path).get("/api/v1/offers/1/3").json()
    assert (body["channel_id"], body["message_id"], body["range"]) == ("1", "3", "90")
    assert body["title"] == AOC and body["store"] == "amazon"
    assert body["stats"] == {"lowest_cents": 139900, "current_cents": 139900, "offer_count": 3}
    assert [s["store"] for s in body["stores"]] == ["amazon", "kabum"]
    amazon = body["stores"][0]
    assert amazon["latest_cents"] == 139900 and amazon["lowest_cents"] == 139900
    assert amazon["offers"] == 2 and amazon["history_cents"] == [150000, 139900]
    assert amazon["cheapest_now"] is True and body["stores"][1]["cheapest_now"] is False
    assert body["other_stores"] is True
    assert [p["price_cents"] for p in body["points"]] == [150000, 144400, 139900]
    assert [(o["store"], o["price_cents"]) for o in body["offers"]] == [
        ("amazon", 139900),
        ("kabum", 144400),
        ("amazon", 150000),
    ]
    assert body["offers"][0]["message_id"] == "3"
    # The chart arrives built, in three sizes, ready to inline.
    assert body["chart_svg"].count("<svg") == 3 and "chart-svg-wide" in body["chart_svg"]


def test_the_range_trims_the_series_but_not_the_stats(tmp_path: Path) -> None:
    client = _history(tmp_path)
    body = client.get("/api/v1/offers/1/3", params={"range": "30"}).json()
    assert body["range"] == "30" and len(body["points"]) == 3
    short = _client(
        tmp_path / "other",
        offer(1, title=AOC, store="amazon", price=150000, at=NOW - timedelta(days=60)),
        offer(2, title=AOC, store="amazon", price=139900, at=NOW - timedelta(days=1)),
    )
    trimmed = short.get("/api/v1/offers/1/2", params={"range": "30"}).json()
    assert [p["price_cents"] for p in trimmed["points"]] == [139900]
    assert trimmed["stats"]["offer_count"] == 2
    assert trimmed["stats"]["lowest_cents"] == 139900


def test_an_unknown_range_is_a_validation_error(tmp_path: Path) -> None:
    r = _history(tmp_path).get("/api/v1/offers/1/3", params={"range": "7"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation"


def test_a_product_without_other_stores_says_so(tmp_path: Path) -> None:
    client = _history(tmp_path)
    body = client.get("/api/v1/offers/1/4").json()
    assert body["other_stores"] is False and len(body["stores"]) == 1


def test_an_unknown_product_a_coupon_or_a_bad_id_is_a_404(tmp_path: Path) -> None:
    client = _client(tmp_path, _coupon(1))
    for path in (
        "/api/v1/offers/1/999",
        "/api/v1/offers/1/1",
        "/api/v1/offers/x/1",
        f"/api/v1/offers/1/{2**64}",
    ):
        r = client.get(path)
        assert r.status_code == 404, path
        assert r.json()["error"]["code"] == "not_found"


def test_big_telegram_ids_stay_strings_in_the_product(tmp_path: Path) -> None:
    big = -9007199254740993
    client = _client(tmp_path, offer(5, channel_id=big, title=AOC, store="amazon", price=150000))
    body = client.get(f"/api/v1/offers/{big}/5").json()
    assert body["channel_id"] == str(big)
    assert body["offers"][0]["channel_id"] == str(big)


# --- coupons -----------------------------------------------------------------------------------


def test_coupons_list_only_coupons_newest_first_with_their_fields(tmp_path: Path) -> None:
    tiers = (CouponTier("10% OFF", 7900, 4000, ("ABC",)), CouponTier("15% OFF", 15900, None, ()))
    client = _client(
        tmp_path,
        _coupon(1, at=NOW - timedelta(hours=5), title="Cupom Antigo"),
        _coupon(2, at=NOW - timedelta(hours=1), coupon=("ABC",), coupon_tiers=tiers),
        _product(3),
    )
    body = client.get("/api/v1/coupons").json()
    assert [i["message_id"] for i in body["items"]] == ["2", "1"]
    card = body["items"][0]
    assert card["kind"] == "coupon" and card["coupons"] == ["ABC"] and card["store"] == "shopee"
    assert card["coupon_tiers"][0] == {
        "discount": "10% OFF",
        "min_cents": 7900,
        "cap_cents": 4000,
        "codes": ["ABC"],
    }
    assert body["newest_cursor"] and body["next_cursor"] is None


def test_coupons_are_active_by_default_and_all_with_active_false(tmp_path: Path) -> None:
    client = _client(
        tmp_path,
        _coupon(1, at=NOW - timedelta(hours=40)),
        _coupon(2, at=NOW - timedelta(hours=1)),
    )
    assert [i["message_id"] for i in client.get("/api/v1/coupons").json()["items"]] == ["2"]
    everything = client.get("/api/v1/coupons", params={"active": "false"}).json()
    assert [i["message_id"] for i in everything["items"]] == ["2", "1"]


def test_coupons_filter_by_store_and_by_store_name_in_the_search(tmp_path: Path) -> None:
    client = _client(
        tmp_path,
        _coupon(1, store="shopee"),
        _coupon(2, store="mercadolivre", at=NOW - timedelta(hours=2)),
    )
    get = client.get
    assert [
        i["store"] for i in get("/api/v1/coupons", params={"store": "shopee"}).json()["items"]
    ] == ["shopee"]
    found = get("/api/v1/coupons", params={"q": "mercado livre"}).json()["items"]
    assert [i["store"] for i in found] == ["mercadolivre"]


def test_coupons_paginate(tmp_path: Path) -> None:
    client = _client(tmp_path, *[_coupon(i, at=NOW - timedelta(minutes=i)) for i in range(1, 8)])
    first = client.get("/api/v1/coupons", params={"limit": 4}).json()
    second = client.get(
        "/api/v1/coupons", params={"limit": 4, "cursor": first["next_cursor"]}
    ).json()
    assert len(first["items"]) == 4 and len(second["items"]) == 3
    assert second["next_cursor"] is None


def test_the_new_coupons_count_and_the_store_options(tmp_path: Path) -> None:
    client = _client(tmp_path, _coupon(1, store="shopee"), _coupon(2, store="kabum"))
    cursor = client.get("/api/v1/coupons").json()["newest_cursor"]
    assert client.get("/api/v1/coupons/new", params={"since": cursor}).json()["count"] == 0
    assert client.get("/api/v1/coupons/new").status_code == 400
    options = client.get("/api/v1/coupons/filters").json()
    assert {o["key"] for o in options} == {"shopee", "kabum"}
