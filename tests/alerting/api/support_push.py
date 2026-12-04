import dataclasses
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from tests.apps.web_support import CSRF, PASSWORD, make_settings
from tests.apps.web_support import login as api_login
from tests.fakes.push_sender import FakePushSender
from velkgram.alerting.adapters.sqlite.push_subscriptions import SqlitePushSubscriptionStore
from velkgram.alerting.adapters.vapid_keys import generate_vapid_keys
from velkgram.alerting.domain.push import PushSubscription
from velkgram.apps.storage import MIGRATION_PACKAGES
from velkgram.apps.web.main import create_app
from velkgram.shared.config import Settings
from velkgram.shared.db import connect
from velkgram.shared.migrate import apply_migrations

FCM = "https://fcm.googleapis.com/fcm/send/"
KEYS = {
    "p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u",
    "auth": "tBHItJI5svbpez7KI4CCXg",
}
PUBLIC_KEY = generate_vapid_keys()[1]


def _settings(tmp_path: Path, *, push: bool = True) -> Settings:
    base = make_settings(tmp_path)
    if not push:
        return base
    private, public = generate_vapid_keys()
    return dataclasses.replace(
        base,
        vapid_private_key=private,
        vapid_public_key=public,
        vapid_subject="mailto:owner@example.com",
    )


def _client(
    tmp_path: Path,
    *,
    push: bool = True,
    login: str | None = "admin",
    sender: FakePushSender | None = None,
) -> tuple[TestClient, Settings, FakePushSender]:
    settings = _settings(tmp_path, push=push)
    conn = connect(settings.db_path)
    try:
        apply_migrations(conn, MIGRATION_PACKAGES)
    finally:
        conn.close()
    fake = sender or FakePushSender()
    client = TestClient(create_app(settings, push_sender=fake), follow_redirects=False)
    if login == "admin":
        assert api_login(client, "admin", PASSWORD).status_code == 200
    return client, settings, fake


def _ana(settings: Settings, tmp_path: Path, sender: FakePushSender) -> TestClient:
    from velkgram.accounts import Role, UserCommands
    from velkgram.accounts.adapters.sqlite.repository import SqliteUserRepository
    from velkgram.apps.web.auth import hash_password, verify_password
    from velkgram.shared.adapters.clock_system import SystemClock

    conn = connect(settings.db_path)
    try:
        repo = SqliteUserRepository(conn)
        if repo.get_by_username("ana") is None:
            UserCommands(repo, SystemClock(), hash_password, verify_password).create(
                "ana", "senha-forte-1", Role.USER
            )
    finally:
        conn.close()
    client = TestClient(create_app(settings, push_sender=sender), follow_redirects=False)
    assert api_login(client, "ana", "senha-forte-1").status_code == 200
    return client


def _rows(settings: Settings, user_id: int) -> list[PushSubscription]:
    conn = connect(settings.db_path)
    try:
        return SqlitePushSubscriptionStore(conn).for_user(user_id)
    finally:
        conn.close()


def _subscribe(client: TestClient, name: str = "a", **overrides: object) -> int:
    body: dict[str, object] = {"endpoint": f"{FCM}{name}", "keys": dict(KEYS)}
    body.update(overrides)
    return client.post("/api/v1/push/subscribe", json=body, headers=CSRF).status_code


def _seed(settings: Settings, user_id: int, name: str) -> None:
    conn = connect(settings.db_path)
    try:
        SqlitePushSubscriptionStore(conn).add(
            PushSubscription(
                None, user_id, f"{FCM}{name}", KEYS["p256dh"], KEYS["auth"], datetime.now(UTC)
            )
        )
    finally:
        conn.close()


# --- disabled on the server ---------------------------------------------------------------
