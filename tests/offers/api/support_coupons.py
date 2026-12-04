from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path

from fastapi.testclient import TestClient

from tests.apps.web_support import make_client
from tests.fakes.clock import FakeClock
from tests.offers.adapters._queries_helpers import offer, put
from velkgram.offers.domain.models import Offer, OfferKind
from velkgram.shared.db import connect

NOW = datetime(2026, 1, 1, 14, 0, tzinfo=UTC)
PALIT = "Placa de Video Palit RTX 5070\n\nR$ 4679\n-CUPOM: ZAFADINHO10\n\nhttps://cutt.ly/XyIWx4MZ"
SHOPEE = (
    "Cupom Shopee\n\nR$ 10 OFF em R$ 40: QIP98Q1ZXO\n\n-Resgate aqui:\n"
    "https://s.shopee.com.br/70GSVaUJxC"
)


def _product(mid: int = 1, **kw: object) -> Offer:
    base = {
        "title": "Placa de Video Palit RTX 5070",
        "price": 467900,
        "text": PALIT,
        "coupon": ("ZAFADINHO10",),
        "at": NOW - timedelta(hours=1),
    }
    return offer(mid, **{**base, **kw})  # type: ignore[arg-type]


def _coupon(mid: int = 2, **kw: object) -> Offer:
    base = {
        "title": "Cupom Shopee",
        "price": None,
        "text": SHOPEE,
        "coupon": ("QIP98Q1ZXO",),
        "kind": OfferKind.coupon,
        "comparable": False,
        "store": "shopee",
        "at": NOW - timedelta(hours=1),
    }
    return offer(mid, **{**base, **kw})  # type: ignore[arg-type]


def _client(tmp_path: Path, *offers: Offer) -> TestClient:
    tmp_path.mkdir(parents=True, exist_ok=True)
    client = make_client(tmp_path, clock=FakeClock(NOW))
    conn = connect(tmp_path / "web.db")
    try:
        put(conn, *offers)
    finally:
        conn.close()
    return client


class _Buttons(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.copy: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "button" and "data-copy" in dict(attrs):
            self.copy.append(dict(attrs))


def _copy_buttons(page: str) -> list[dict[str, str | None]]:
    parser = _Buttons()
    parser.feed(page)
    return parser.copy


def _section(page: str, marker: str) -> str:
    start = page.index(marker)
    return page[start : page.index("</section>", start)]
