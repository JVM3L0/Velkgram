"""Shared pieces of the `/api/v1` layer: the error shape, the CSRF guard and JSON auth guards."""

from typing import Annotated, Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from velkgram.accounts import Role, User
from velkgram.apps.storage import user_repo
from velkgram.apps.web.deps import SESSION_KEY, get_conn
from velkgram.shared.db import Database

API_PREFIX = "/api/v1"
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "velkgram"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

_STATUS_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    429: "rate_limited",
}


class ApiError(Exception):
    """An error with a stable `code` for programs and a pt-BR `message` for people."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields or {}


def error_body(code: str, message: str, fields: dict[str, str] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "fields": fields or {}}}


def _json_error(
    status_code: int, code: str, message: str, fields: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(error_body(code, message, fields), status_code=status_code)


def _is_api(request: Request) -> bool:
    return request.url.path == API_PREFIX or request.url.path.startswith(API_PREFIX + "/")


def _field_name(loc: tuple[Any, ...]) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path")]
    return ".".join(parts) or "body"


def install_api_errors(app: FastAPI) -> None:
    """JSON errors for `/api/v1`; every other path keeps FastAPI's own handlers."""

    async def on_api_error(request: Request, exc: Exception) -> Response:
        assert isinstance(exc, ApiError)
        return _json_error(exc.status_code, exc.code, exc.message, exc.fields)

    async def on_http_error(request: Request, exc: Exception) -> Response:
        assert isinstance(exc, StarletteHTTPException)
        if not _is_api(request):
            return await http_exception_handler(request, exc)
        code = _STATUS_CODES.get(exc.status_code, "error")
        return _json_error(exc.status_code, code, str(exc.detail))

    async def on_validation_error(request: Request, exc: Exception) -> Response:
        assert isinstance(exc, RequestValidationError)
        if not _is_api(request):
            return await request_validation_exception_handler(request, exc)
        fields = {_field_name(tuple(e["loc"])): str(e["msg"]) for e in exc.errors()}
        return _json_error(400, "validation", "Dados inválidos", fields)

    app.add_exception_handler(ApiError, on_api_error)
    app.add_exception_handler(StarletteHTTPException, on_http_error)
    app.add_exception_handler(RequestValidationError, on_validation_error)


def csrf_guard(request: Request) -> None:
    """Rejects a state-changing call that a cross-site form could have sent.

    A browser form cannot add a custom header, so requiring one is enough next to the
    `SameSite=Lax` session cookie; an `Origin` from another host is refused as well.
    """
    if request.method in _SAFE_METHODS:
        return
    if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise ApiError(403, "csrf", "Requisição recusada")
    origin = request.headers.get("origin")
    if origin is not None and urlparse(origin).netloc != request.headers.get("host"):
        raise ApiError(403, "csrf", "Requisição recusada")


def require_api_user(request: Request, conn: Annotated[Database, Depends(get_conn)]) -> User:
    """The logged-in user (re-read on every call), or a JSON 401, never a redirect."""
    user_id = request.session.get(SESSION_KEY)
    user = user_repo(conn).get(user_id) if isinstance(user_id, int) else None
    if user is None or not user.enabled or not user.password_hash:
        request.session.clear()
        raise ApiError(401, "unauthenticated", "Faça login para continuar")
    request.state.user = user
    return user


def require_api_admin(user: Annotated[User, Depends(require_api_user)]) -> User:
    if user.role is not Role.ADMIN:
        raise ApiError(403, "forbidden", "Acesso restrito ao administrador")
    return user


__all__ = [
    "API_PREFIX",
    "CSRF_HEADER",
    "CSRF_VALUE",
    "ApiError",
    "csrf_guard",
    "error_body",
    "install_api_errors",
    "require_api_admin",
    "require_api_user",
]
