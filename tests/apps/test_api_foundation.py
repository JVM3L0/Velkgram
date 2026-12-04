"""The `/api/v1` layer: mounting, the error shape, the CSRF guard and the JSON auth guards."""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from tests.apps.web_support import PASSWORD, make_client, make_user_client
from velkgram.accounts import User
from velkgram.apps.web.api import API_PREFIX, build_api_router
from velkgram.apps.web.api_support import (
    CSRF_HEADER,
    CSRF_VALUE,
    require_api_admin,
    require_api_user,
)
from velkgram.shared.api_errors import ApiError

CSRF = {CSRF_HEADER: CSRF_VALUE}


class Body(BaseModel):
    count: int


def _probe_routes(app: FastAPI) -> None:
    """Routes under `/api/v1` that exist only in these tests."""
    router = build_api_router()

    @router.get("/probe/me")
    def me(user: Annotated[User, Depends(require_api_user)]) -> dict[str, str]:
        return {"username": user.username}

    @router.get("/probe/admin")
    def admin(user: Annotated[User, Depends(require_api_admin)]) -> dict[str, str]:
        return {"username": user.username}

    @router.post("/probe/write")
    def write(body: Body) -> dict[str, int]:
        return {"count": body.count}

    @router.get("/probe/boom")
    def boom() -> None:
        raise ApiError(400, "invalid_thing", "Coisa inválida", {"name": "Informe um nome"})

    app.include_router(router)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    c = make_client(tmp_path, login=False)
    _probe_routes(c.app)  # type: ignore[arg-type]
    yield c


def _logged(client: TestClient) -> TestClient:
    r = client.post("/login", data={"username": "admin", "password": PASSWORD})
    assert r.status_code == 303
    return client


def test_the_api_router_lives_under_api_v1() -> None:
    assert API_PREFIX == "/api/v1"
    assert build_api_router().prefix == "/api/v1"


def _write_operations(client: TestClient) -> list[tuple[str, str]]:
    paths = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    return [
        (method.upper(), re.sub(r"\{[^}]+\}", "1", path))
        for path, ops in paths.items()
        if path.startswith(API_PREFIX + "/")
        for method in ops
        if method.upper() not in {"GET", "HEAD", "OPTIONS"}
    ]


def test_every_api_write_route_runs_the_csrf_guard(client: TestClient) -> None:
    """Walks the generated route table, so a route added later cannot skip the guard."""
    operations = _write_operations(client)
    assert ("POST", "/api/v1/probe/write") in operations
    _logged(client)
    accepted = [
        (m, p)
        for m, p in operations
        if client.request(m, p, json={}).json().get("error", {}).get("code") != "csrf"
    ]
    assert accepted == []


def test_a_write_without_the_header_is_refused(client: TestClient) -> None:
    r = _logged(client).post("/api/v1/probe/write", json={"count": 1})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf"


def test_a_write_from_another_origin_is_refused(client: TestClient) -> None:
    r = _logged(client).post(
        "/api/v1/probe/write",
        json={"count": 1},
        headers={**CSRF, "Origin": "https://evil.example"},
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf"


def test_a_write_with_the_header_and_the_same_origin_passes(client: TestClient) -> None:
    r = _logged(client).post(
        "/api/v1/probe/write", json={"count": 2}, headers={**CSRF, "Origin": "http://testserver"}
    )
    assert r.status_code == 200 and r.json() == {"count": 2}


def test_reads_do_not_need_the_header(client: TestClient) -> None:
    assert _logged(client).get("/api/v1/probe/me").json() == {"username": "admin"}


def test_without_a_session_the_answer_is_a_json_401_not_a_redirect(client: TestClient) -> None:
    r = client.get("/api/v1/probe/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthenticated"
    assert "location" not in r.headers


def test_a_non_admin_gets_a_json_403(tmp_path: Path) -> None:
    c = make_user_client(tmp_path, "maria")
    _probe_routes(c.app)  # type: ignore[arg-type]
    r = c.get("/api/v1/probe/admin")
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"


def test_an_admin_passes_the_admin_guard(client: TestClient) -> None:
    assert _logged(client).get("/api/v1/probe/admin").status_code == 200


def test_validation_errors_use_the_error_shape_with_fields(client: TestClient) -> None:
    r = _logged(client).post("/api/v1/probe/write", json={"count": "x"}, headers=CSRF)
    body = r.json()["error"]
    assert r.status_code == 400 and body["code"] == "validation"
    assert "count" in body["fields"]


def test_an_api_error_carries_code_message_and_fields(client: TestClient) -> None:
    r = _logged(client).get("/api/v1/probe/boom")
    assert r.status_code == 400
    assert r.json() == {
        "error": {
            "code": "invalid_thing",
            "message": "Coisa inválida",
            "fields": {"name": "Informe um nome"},
        }
    }


def test_an_unknown_api_path_is_a_json_404(client: TestClient) -> None:
    r = _logged(client).get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_the_pages_keep_their_own_error_handling(client: TestClient) -> None:
    r = client.get("/wishes")  # not logged in: the page redirects, it is not a JSON error
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_a_chunked_body_over_the_cap_is_refused_while_it_is_read(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(8):
            yield b"x" * 8192  # no content-length: the size is only known by reading

    r = _logged(client).post(
        "/api/v1/probe/write",
        content=chunks(),
        headers={**CSRF, "content-type": "application/json"},
    )
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"


def test_a_declared_oversized_body_is_refused_and_small_ones_pass(client: TestClient) -> None:
    big = _logged(client).post(
        "/api/v1/probe/write", json={"count": 1, "pad": "x" * 40000}, headers=CSRF
    )
    assert big.status_code == 413
    ok = client.post("/api/v1/probe/write", json={"count": 1}, headers=CSRF)
    assert ok.status_code == 200


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("get", "/api/v1/offers?q=a%00b", None),
        ("post", "/api/v1/auth/login", '{"username": "a\\u0000", "password": "x"}'),
        ("post", "/api/v1/wishes", '{"name": "a\\u0000b", "required_terms": ["x"]}'),
    ],
)
def test_a_nul_character_is_a_400_not_a_server_error(
    tmp_path: Path, method: str, url: str, body: str | None
) -> None:
    client = make_client(tmp_path)
    headers = {**CSRF, "Content-Type": "application/json"}
    r = client.request(method, url, content=body, headers=headers)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "validation"


def test_the_login_still_accepts_a_normal_json_body_through_the_nul_check(tmp_path: Path) -> None:
    client = make_client(tmp_path, login=False)
    r = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}, headers=CSRF
    )
    assert r.status_code == 200
