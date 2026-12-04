"""A real backend for the front's Playwright tests: a temp database, seeded offers, the React build.

Run by `web/playwright.config.ts` (`uv run python -m tests.e2e_front.server`). The extra route
`POST /__e2e/offer` exists only here: it inserts a fresh offer so a test can watch the banner.
"""

import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import uvicorn
from fastapi import Response

from tests.apps.web_support import PASSWORD, FakeTestSender
from tests.offers.adapters._queries_helpers import offer, put
from velkgram.apps.storage import MIGRATION_PACKAGES
from velkgram.apps.web.auth import hash_password
from velkgram.apps.web.main import create_app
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
        conn.commit()
    finally:
        conn.close()


def main(dist: Path) -> None:
    workdir = Path(tempfile.mkdtemp(prefix="velkgram-e2e-"))
    db = workdir / "e2e.db"
    now = datetime.now(UTC).replace(microsecond=0)
    _seed(db, now)
    settings = Settings(
        db_path=db, web_password_hash=hash_password(PASSWORD), web_secret_key="e2e-secret-key"
    )
    app = create_app(settings, tester=FakeTestSender(), spa_dir=dist)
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

    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("web/dist"))
