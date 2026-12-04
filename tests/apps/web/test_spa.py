"""The React build served at `/app`: files, the index fallback and what it must not swallow."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.apps.web_support import (
    MIGRATION_PACKAGES,
    FakeTestSender,
    apply_migrations,
    make_settings,
)
from velkgram.apps.web.main import create_app
from velkgram.shared.db import connect


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<html>shell</html>")
    (root / "assets" / "app-abc.js").write_text("console.log(1)")
    (root / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("outside")
    return root


def _client(tmp_path: Path, dist: Path | None) -> TestClient:
    settings = make_settings(tmp_path)
    conn = connect(settings.db_path)
    try:
        apply_migrations(conn, MIGRATION_PACKAGES)
    finally:
        conn.close()
    app = create_app(settings, tester=FakeTestSender(), spa_dir=dist)
    return TestClient(app, follow_redirects=False)


def test_the_shell_is_served_for_the_root_and_for_client_routes(tmp_path: Path, dist: Path) -> None:
    client = _client(tmp_path, dist)
    for path in ("/app/", "/app/login", "/app/offers/1/2"):
        r = client.get(path)
        assert r.status_code == 200 and "shell" in r.text
        assert r.headers["cache-control"] == "no-cache"


def test_bare_app_redirects_to_the_slash(tmp_path: Path, dist: Path) -> None:
    r = _client(tmp_path, dist).get("/app")
    assert r.status_code == 307 and r.headers["location"] == "/app/"


def test_hashed_assets_are_cached_for_good_and_plain_files_are_not(
    tmp_path: Path, dist: Path
) -> None:
    client = _client(tmp_path, dist)
    asset = client.get("/app/assets/app-abc.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
    assert client.get("/app/favicon.svg").headers["cache-control"] == "no-cache"


def test_a_missing_asset_is_a_404_not_the_shell(tmp_path: Path, dist: Path) -> None:
    client = _client(tmp_path, dist)
    assert client.get("/app/assets/missing.js").status_code == 404
    assert client.get("/app/nope.png").status_code == 404


@pytest.mark.parametrize(
    "path", ["/app/../secret.txt", "/app/%2e%2e/secret.txt", "/app/..%2fsecret.txt"]
)
def test_a_path_cannot_escape_the_build(tmp_path: Path, dist: Path, path: str) -> None:
    r = _client(tmp_path, dist).get(path)
    assert "outside" not in r.text


def test_other_routes_are_untouched(tmp_path: Path, dist: Path) -> None:
    client = _client(tmp_path, dist)
    assert client.get("/login").status_code == 200
    assert client.get("/static/velkgram.css").status_code == 200
    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/openapi.json").status_code == 401


def test_without_a_build_the_app_does_not_exist(tmp_path: Path) -> None:
    assert _client(tmp_path, tmp_path / "missing").get("/app/").status_code == 404


def test_a_nul_in_the_path_is_not_a_server_error(tmp_path: Path, dist: Path) -> None:
    client = _client(tmp_path, dist)
    assert client.get("/app/%00").status_code in (200, 404)
    assert client.get("/app/assets/%00.js").status_code == 404


def test_head_is_answered_like_get(tmp_path: Path, dist: Path) -> None:
    client = _client(tmp_path, dist)
    assert client.head("/app/").status_code == 200
    assert client.head("/app/assets/app-abc.js").status_code == 200
