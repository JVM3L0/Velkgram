"""The `/api/v1` router: the one place the modules' `api/` routers are mounted."""

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse

from velkgram.accounts import User
from velkgram.apps.web.api_support import API_PREFIX, csrf_guard, reject_nul


def build_api_router(
    *, current_user: Callable[..., User] | None = None, docs: bool = False
) -> APIRouter:
    """Router every module's `api/` router is included into; mounted by `create_app`.

    The CSRF guard is a router-level dependency, so a route added later cannot skip it. With a
    `current_user` guard it also serves the schema to logged-in users, and the Swagger UI when
    `docs` is on (off in production).
    """
    router = APIRouter(prefix=API_PREFIX, dependencies=[Depends(csrf_guard), Depends(reject_nul)])
    if current_user is None:
        return router
    guard = [Depends(current_user)]

    @router.get("/openapi.json", include_in_schema=False, dependencies=guard)
    def openapi(request: Request) -> dict[str, Any]:
        return api_schema(request.app)

    if docs:

        @router.get("/docs", include_in_schema=False, dependencies=guard)
        def swagger() -> HTMLResponse:
            return get_swagger_ui_html(
                openapi_url=f"{API_PREFIX}/openapi.json", title="Velkgram API"
            )

    return router


def _refs(node: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            found.add(ref.rsplit("/", 1)[1])
        for value in node.values():
            found |= _refs(value)
    elif isinstance(node, list):
        for item in node:
            found |= _refs(item)
    return found


def api_schema(app: FastAPI) -> dict[str, Any]:
    """The OpenAPI document of `/api/v1` only, without the Jinja pages and their form bodies."""
    full = app.openapi()
    paths = {p: ops for p, ops in full["paths"].items() if p.startswith(API_PREFIX + "/")}
    available: dict[str, Any] = full.get("components", {}).get("schemas", {})
    needed: set[str] = set()
    pending = _refs(paths)
    while pending:
        name = pending.pop()
        if name in needed or name not in available:
            continue
        needed.add(name)
        pending |= _refs(available[name])
    schema = {k: v for k, v in full.items() if k not in ("paths", "components")}
    schema["paths"] = paths
    schema["components"] = {"schemas": {n: available[n] for n in sorted(needed)}}
    return schema
