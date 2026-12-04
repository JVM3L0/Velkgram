"""A real backend for the front's Playwright tests: a temp database, seeded offers, the React build.

Run by `web/playwright.config.ts` (`uv run python -m tests.e2e_front.server`). The extra route
`POST /__e2e/offer` exists only here: it inserts a fresh offer so a test can watch the banner.
"""

import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from tests.apps.web_support import PASSWORD, FakeTestSender
from tests.offers.adapters._queries_helpers import offer, put
from velkgram.apps.storage import MIGRATION_PACKAGES
from velkgram.apps.web.auth import hash_password
from velkgram.apps.web.main import create_app
from velkgram.offers.domain.models import OfferKind
from velkgram.shared.config import Settings
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations

PORT = 8765
TITLES = [
    ("Monitor Gamer Curvo 34 polegadas 180Hz", 189900, "amazon"),
    ("SSD Kingston NV3 1TB NVMe", 34990, "kabum"),
    ("Teclado Mecânico sem fio Redragon", 22990, "mercadolivre"),
    ("Headset HyperX Cloud II", 29990, "amazon"),
    ("Mouse Logitech G502 Hero", 15990, "kabum"),
    ("Notebook Acer Aspire 5 i5 16GB", 329900, "amazon"),
    ("Cadeira Gamer ThunderX3", 79990, "mercadolivre"),
    ("Webcam Logitech C920s Full HD", 24990, "kabum"),
]


def _seed(db: Path, now: datetime) -> None:
    conn = connect(db)
    try:
        apply_migrations(conn, MIGRATION_PACKAGES)
        for i, (title, price, store) in enumerate(TITLES, start=1):
            at = now - timedelta(minutes=10 * i)
            put(
                conn,
                offer(
                    i,
                    channel_id=-1001234567890123,
                    at=at,
                    title=title,
                    price=price,
                    store=store,
                    text=title,  # the search reads the text, so it must differ per offer
                ),
            )
        for k, (title, store) in enumerate(
            [
                ("Cupom Amazon R$ 20 OFF acima de R$ 150", "amazon"),
                ("Cupom KaBuM 10% OFF", "kabum"),
            ],
            start=800,
        ):
            put(
                conn,
                offer(
                    k,
                    channel_id=-1001234567890123,
                    at=now - timedelta(minutes=30 * (k - 799)),
                    title=title,
                    price=None,
                    store=store,
                    text=title,
                    kind=OfferKind.coupon,
                    coupon=("PROMO" + str(k),),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _seed_account(app: FastAPI, db: Path, now: datetime) -> None:
    """Wishes, their matches, alerts, channels and a user, for screens that need data."""
    from tests.offers.adapters._queries_helpers import match
    from velkgram.offers.adapters.sqlite.repository import SqliteOfferRepository
    from velkgram.offers.domain.models import MatchSource, RetroRun, RetroStatus

    headers = {"X-Requested-With": "velkgram"}
    with TestClient(app) as api:
        api.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}, headers=headers
        )
        wishes = [
            {
                "name": "SSD 1TB NVMe",
                "required_terms": ["ssd", "1tb"],
                "excluded_terms": ["usado"],
                "max_price_cents": 35000,
                "enabled": True,
            },
            {
                "name": "Monitor gamer curvo",
                "required_terms": ["monitor", "curvo"],
                "excluded_terms": [],
                "max_price_cents": 200000,
                "enabled": True,
            },
            {
                "name": "Teclado mecânico",
                "required_terms": ["teclado"],
                "excluded_terms": [],
                "max_price_cents": 25000,
                "enabled": False,
            },
        ]
        for w in wishes:
            assert api.post("/api/v1/wishes", json=w, headers=headers).status_code == 201
        for ref in ("@promos_br", "@ofertas_tech"):
            api.post("/api/v1/channels", json={"ref": ref}, headers=headers)
        api.post("/api/v1/users", json={"username": "ana", "role": "user"}, headers=headers)
    conn = connect(db)
    try:
        repo = SqliteOfferRepository(conn)
        for n, (days, price) in enumerate(
            [(40, 41990), (30, 38990), (20, 36990), (9, 34990), (3, 32990), (1, 29990)], start=500
        ):
            o = offer(
                n,
                channel_id=-1001234567890123,
                at=now - timedelta(days=days),
                title=f"SSD Kingston 1TB NVMe {n}",
                price=price,
                store="kabum",
                text=f"SSD Kingston 1TB NVMe {n}",
            )
            put(conn, o)
            repo.add_match(match(1, o, MatchSource.live if days < 10 else MatchSource.retro))
        repo.save_retro_run(RetroRun(1, "fp", RetroStatus.done, now, now, None))
        for n, price in enumerate([29990, 32990, None], start=500):
            conn.execute(
                "INSERT INTO alerts (wish_id, channel_id, message_id, price_cents, "
                "price_unknown, dedup_key, status, attempts, created_at, "
                "latency_telegram_ms, latency_internal_ms) "
                "VALUES (1, ?, ?, ?, ?, ?, 'sent', 1, ?, 120, 80)",
                (
                    -1001234567890123,
                    n,
                    price,
                    price is None,
                    f"k{n}",
                    (now - timedelta(minutes=10 * (n - 499))).isoformat(),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def main(dist: Path, port: int = PORT) -> None:
    workdir = Path(tempfile.mkdtemp(prefix="velkgram-e2e-"))
    db = workdir / "e2e.db"
    now = datetime.now(UTC).replace(microsecond=0)
    _seed(db, now)
    settings = Settings(
        db_path=db, web_password_hash=hash_password(PASSWORD), web_secret_key="e2e-secret-key"
    )
    app = create_app(settings, tester=FakeTestSender(), spa_dir=dist)
    _seed_account(app, db, now)
    counter = {"next": 1000}

    @app.post("/__e2e/offer", include_in_schema=False)
    def new_offer() -> Response:
        counter["next"] += 1
        conn = connect(db)
        try:
            put(
                conn,
                offer(
                    counter["next"],
                    channel_id=-1001234567890123,
                    at=datetime.now(UTC).replace(microsecond=0),
                    title=f"Oferta nova {counter['next']}",
                    text=f"Oferta nova {counter['next']}",
                    price=9990,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return Response(status_code=204)

    print(
        "\nVelkgram local: fictional data in a temporary database; no collector, no Telegram,"
        " nothing leaves this machine.\n"
        f"  app          http://127.0.0.1:{port}/   (rebuild with `pnpm build` in web/)\n"
        f"  login        admin / {PASSWORD}\n"
        f"  live reload  cd web && VELKGRAM_BACKEND=http://127.0.0.1:{port} pnpm dev\n",
        flush=True,
    )
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    args = sys.argv[1:]
    port = int(args[args.index("--port") + 1]) if "--port" in args else PORT
    paths = [
        a
        for i, a in enumerate(args)
        if not a.startswith("--") and (i == 0 or args[i - 1] != "--port")
    ]
    main(Path(paths[0]) if paths else Path("web/dist"), port)
