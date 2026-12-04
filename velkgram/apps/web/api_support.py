"""Shared pieces of the `/api/v1` layer: the error shape, the CSRF guard and JSON auth guards."""

from typing import Annotated, Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from velkgram.accounts import Role, User
from velkgram.apps.web.deps import get_conn, session_user
from velkgram.shared.api_errors import ApiError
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


async def reject_nul(request: Request) -> None:
    """A NUL character in the path, query or JSON body is a 400.

    Postgres text cannot hold it (the driver raises, which would be a 500), and no field of
    this API can legitimately contain one.
    """
    if "\x00" in request.url.path or "\x00" in request.url.query or "%00" in request.url.query:
        raise ApiError(400, "validation", "Dados inválidos")
    body = await request.body()
    if b"\x00" in body or b"\\u0000" in body.lower():
        raise ApiError(400, "validation", "Dados inválidos")


def require_api_user(request: Request, conn: Annotated[Database, Depends(get_conn)]) -> User:
    """The logged-in user (re-read on every call), or a JSON 401, never a redirect."""
    user = session_user(request, conn)
    if user is None:
        raise ApiError(401, "unauthenticated", "Faça login para continuar")
    return user


def require_api_admin(user: Annotated[User, Depends(require_api_user)]) -> User:
    if user.role is not Role.ADMIN:
        raise ApiError(403, "forbidden", "Acesso restrito ao administrador")
    return user


__all__ = [
    "API_PREFIX",
    "CSRF_HEADER",
    "CSRF_VALUE",
    "ApiBodyLimit",
    "ApiError",
    "csrf_guard",
    "error_body",
    "install_api_errors",
    "reject_nul",
    "require_api_admin",
    "require_api_user",
]


MAX_API_BODY = 32 * 1024
"""Every JSON body of the API is a few KB at most; a bigger one is refused while it is read."""


class ApiBodyLimit:
    """ASGI middleware: a request body over `max_bytes` gets a JSON 413, chunked or not.

    A chunked body has no declared size, so it is counted while read: once over the cap the
    rest is cut off and whatever the app answers to the truncated body is replaced by the 413.
    """

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_API_BODY) -> None:
        self._app = app
        self._max = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not (path == API_PREFIX or path.startswith(API_PREFIX + "/")):
            await self._app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self._max:
            await self._refuse(scope, receive, send)
            return
        seen = 0
        tripped = False

        async def counted() -> Message:
            nonlocal seen, tripped
            if tripped:
                return {"type": "http.request", "body": b"", "more_body": False}
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self._max:
                    tripped = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def guarded(message: Message) -> None:
            if not tripped:
                await send(message)

        await self._app(scope, counted, guarded)
        if tripped:
            await self._refuse(scope, receive, send)

    @staticmethod
    async def _refuse(scope: Scope, receive: Receive, send: Send) -> None:
        response = _json_error(413, "payload_too_large", "Corpo grande demais")
        await response(scope, receive, send)
