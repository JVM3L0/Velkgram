"""Search parity: the Postgres full-text search must return what SQLite FTS5 returned.

The expected ids were produced by the SQLite implementation on this very data set; both backends
run the same cases, so a drift on either side fails here.
"""

import pytest

from tests.offers.adapters._queries_helpers import offer, put
from tests.offers.adapters.conftest import Db
from velkgram.offers.ports.queries import FeedFilter

# (title, text) per message id, ids 1..N.
DATA: list[tuple[str, str]] = [
    ("Pão de queijo congelado 1kg", "Pão de queijo tradicional, pacote de 1kg. Corre!"),
    ("Notebook Acer Aspire 5 i5 16GB", "Notebook Acer Aspire 5, Intel i5, 16GB RAM, SSD 512GB"),
    ("iPhone 15 128GB Preto", "Apple iPhone 15 128GB por R$ 4.599,90 https://amzn.to/abc123"),
    ("Smart TV 55 4K Samsung", "Smart TV Samsung 55 polegadas 4K Crystal UHD, 2.5 de nota"),
    ("Cafeteira Elétrica Mondial", "Cafeteira elétrica Mondial 30 xícaras. Última unidade!"),
    ("Fone JBL Tune 510BT", "Fone de ouvido bluetooth JBL Tune 510BT - cupom JBL10"),
    ("Placa de Vídeo RTX 4060", "Placa de vídeo GeForce RTX 4060 8GB Gigabyte, 12x sem juros"),
    ("Monitor Gamer LG 27 144Hz", "Monitor Gamer LG UltraGear 27'' 144Hz IPS - R$ 899"),
    ("Café Pilão 500g", "Café torrado e moído Pilão tradicional 500g"),
    ("Camiseta Básica Algodão", "Camiseta 100% algodão; várias cores (P/M/G) e tamanhos"),
    ("Tênis Nike Air Max", "Tênis Nike Air Max 90 - tamanho 42, com 30% OFF"),
    ("Mouse Logitech G203", "Mouse gamer Logitech G203 RGB, 8000 DPI, cabo trançado"),
    ("Ração Golden 15kg", "Ração Golden fórmula cães adultos 15kg frete grátis"),
    ("SSD Kingston NV2 1TB", "SSD Kingston NV2 1TB NVMe M.2 - leitura 3500MB/s"),
]

# query -> expected message ids, newest first (the feed order).
CASES: list[tuple[str, list[int]]] = [
    ("pao", [1]),
    ("PÃO", [1]),
    ("pão de queijo", [1]),
    ("cafe", [9, 5]),
    ("café", [9, 5]),
    ("eletrica", [5]),
    ("not", [4, 2]),  # a prefix: "nota" matches too
    ("note", [2]),
    ("iphone 15", [3]),
    ("iphone-15", [3]),
    ("iphone15", []),
    ("amzn", [3]),
    ("abc123", [3]),
    ("2.5", [4]),
    ("4.599", [3]),
    ("jbl10", [6]),
    ("jbl tune", [6]),
    ("rtx 4060 8gb", [7]),
    ("12x", [7]),
    ("27", [8]),
    ("144hz", [8]),
    ("algodao cores", [10]),
    ("100", [10]),
    ("30", [11, 5]),
    ("nike air", [11]),
    ("golden 15kg", [13]),
    ("nvme m.2", [14]),
    ("3500mb", [14]),
    ("ssd", [14, 2]),
    ("ssd 512", [2]),
    ("kingston nv2 1tb", [14]),
    ("tv 4k", [4]),
    ("notebook mouse", []),
    ("zzzzzz", []),
    ("'' OR 1=1 --", []),
    ('"quoted', []),
    ("*", []),
    ("   ", []),
]


@pytest.fixture
def seeded(conn: Db) -> Db:
    put(conn, *(offer(i + 1, title=t, text=x) for i, (t, x) in enumerate(DATA)))
    return conn


@pytest.mark.parametrize(("query", "expected"), CASES, ids=[c[0] or "empty" for c in CASES])
def test_search_returns_what_fts5_returned(seeded: Db, query: str, expected: list[int]) -> None:
    f = FeedFilter(query, None, None, (), False, None)
    got = [c.message_id for c in seeded.queries().feed(f, None, 50).cards]
    if not any(ch.isalnum() for ch in query):
        expected = list(range(len(DATA), 0, -1))  # no usable term: no filter at all
    assert got == expected


def test_a_purged_offer_text_leaves_the_search(conn: Db) -> None:
    from datetime import timedelta

    from tests.offers.adapters._queries_helpers import T0

    put(conn, offer(1, title="Notebook Acer", text="Notebook Acer 16GB"))
    flt = FeedFilter("acer", None, None, (), False, None)
    assert [c.message_id for c in conn.queries().feed(flt, None).cards] == [1]
    conn.repo().purge_text_before(T0 + timedelta(days=1))
    assert conn.queries().feed(flt, None).cards == ()


def test_ts_query_builds_phrase_terms_with_a_prefix_on_the_last_one() -> None:
    from velkgram.offers.adapters.postgres.queries import ts_query

    assert ts_query('ssd "x') == "('ssd') & ('x':*)"
    assert ts_query("iphone-15 pro") == "('iphone' <-> '15') & ('pro':*)"
    assert ts_query("- *") is None
    assert ts_query("   ") is None
    assert ts_query("it's") == "('it' <-> 's':*)"
    assert ts_query("a:b") == "('a' <-> 'b':*)"  # no tsquery syntax gets through
