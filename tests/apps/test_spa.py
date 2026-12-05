"""The React build served at the site root: files, the shell fallback, what it must not swallow."""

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
    (root / "sw.js").write_text("// worker")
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
    for path in ("/", "/login", "/wishes/3/edit", "/produto/-100/2"):
        r = client.get(path)
        assert r.status_code == 200 and "shell" in r.text
        assert r.headers["cache-control"] == "no-cache"


def test_hashed_assets_are_cached_for_good_and_plain_files_are_not(
    tmp_path: Path, dist: Path
) -> None:
    client = _client(tmp_path, dist)
    asset = client.get("/assets/app-abc.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
    assert client.get("/favicon.svg").headers["cache-control"] == "no-cache"
    # The service worker is a plain file at the root: its scope is the whole site.
    worker = client.get("/sw.js")
    assert worker.status_code == 200 and worker.headers["cache-control"] == "no-cache"


def test_a_missing_asset_is_a_404_not_the_shell(tmp_path: Path, dist: Path) -> None:
    client = _client(tmp_path, dist)
    assert client.get("/assets/missing.js").status_code == 404
    assert client.get("/nope.png").status_code == 404


@pytest.mark.parametrize("path", ["/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt"])
def test_a_path_cannot_escape_the_build(tmp_path: Path, dist: Path, path: str) -> None:
    r = _client(tmp_path, dist).get(path)
    assert "outside" not in r.text


def test_the_api_the_pictures_and_the_health_check_are_not_swallowed(
    tmp_path: Path, dist: Path
) -> None:
    client = _client(tmp_path, dist)
    assert client.get("/api/v1/me").status_code == 401  # the API's own answer
    unknown = client.get("/api/v1/nope")
    assert unknown.status_code == 404 and "shell" not in unknown.text
    assert (
        unknown.json()["error"]["code"] == "not_found"
    )  # the API's error shape, not an empty body
    assert client.get("/img/1/2").status_code == 401  # needs a session; not the shell
    assert client.get("/img/missing").status_code in (401, 404)
    assert client.get("/healthz").json() == {"status": "ok"}


def test_a_nul_in_the_path_is_not_a_server_error(tmp_path: Path, dist: Path) -> None:
    client = _client(tmp_path, dist)
    assert client.get("/%00").status_code in (200, 404)
    assert client.get("/assets/%00.js").status_code == 404


def test_head_is_answered_like_get(tmp_path: Path, dist: Path) -> None:
    client = _client(tmp_path, dist)
    assert client.head("/").status_code == 200
    assert client.head("/assets/app-abc.js").status_code == 200


def test_without_a_build_the_front_does_not_exist(tmp_path: Path) -> None:
    assert _client(tmp_path, tmp_path / "missing").get("/").status_code == 404
    assert _client(tmp_path, None).get("/login").status_code == 404


def test_the_front_is_sent_with_its_security_headers(tmp_path: Path, dist: Path) -> None:
    client = _client(tmp_path, dist)
    for path in ("/", "/assets/app-abc.js", "/sw.js"):
        h = client.get(path).headers
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert "script-src 'self'" in h["content-security-policy"]
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    # The API's JSON carries none of that (it is not a document).
    assert "content-security-policy" not in client.get("/api/v1/me").headers
