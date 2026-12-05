"""Serves the built React front (`web/dist`) at the site root, with `index.html` for client routes.

The front is static files only; the backend never imports anything from `web/`. Where it lives is
`WEB_DIST_DIR` (default `web/dist`, relative to the working directory: the repo root, or `/app` in
the Docker image).
Mounted after every other route, so the API, the pictures and the health check win; a path that
belongs to them but does not exist is a 404, never the app shell.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, Response

from velkgram.apps.web.api_support import error_body

_IMMUTABLE = "public, max-age=31536000, immutable"  # Vite hashes the names under assets/
_NOT_THE_FRONT = ("api/", "img/")  # their misses are real 404s

# What the browser may do with the front: its own scripts, styles and fonts; pictures from any
# https site (offer images); XHR only to this origin; never framed, no plugins.
_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https:; font-src 'self'; connect-src 'self'; worker-src 'self'; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
}


def _file_in(dist: Path, relative: str) -> Path | None:
    """The file under `dist` for `relative`, or None when it is missing or escapes `dist`."""
    try:
        candidate = (dist / relative).resolve()
        if not candidate.is_relative_to(dist) or not candidate.is_file():
            return None
    except (ValueError, OSError):  # a NUL in the path, or a name the filesystem refuses
        return None
    return candidate


def mount_spa(app: FastAPI, dist: Path | None) -> bool:
    """Adds the catch-all route when `dist` holds a build; returns whether it did."""
    if dist is None:
        return False
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        return False

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def serve(path: str) -> Response:
        if path.startswith(_NOT_THE_FRONT) or path in ("api", "img"):
            return JSONResponse(error_body("not_found", "Não encontrado"), status_code=404)
        found = _file_in(root, path) if path else None
        if found is not None:
            immutable = found.is_relative_to(root / "assets")
            cache = _IMMUTABLE if immutable else "no-cache"
            return FileResponse(found, headers={"Cache-Control": cache, **_SECURITY_HEADERS})
        if "." in path.rsplit("/", 1)[-1]:
            return Response(status_code=404)  # a missing asset is a 404, not the app shell
        return FileResponse(index, headers={"Cache-Control": "no-cache", **_SECURITY_HEADERS})

    return True
