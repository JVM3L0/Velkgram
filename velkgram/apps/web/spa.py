"""Serves the built React front (`web/dist`) at `/app`, with `index.html` for client routes.

The front is static files only; the backend never imports anything from `web/`. In the Docker
image `dist/` is copied to `/app/web/dist`, the same place relative to the package as in the repo.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse, Response

SPA_PREFIX = "/app"
DEFAULT_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"
_IMMUTABLE = "public, max-age=31536000, immutable"  # Vite hashes the names under assets/


def _file_in(dist: Path, relative: str) -> Path | None:
    """The file under `dist` for `relative`, or None when it is missing or escapes `dist`."""
    try:
        candidate = (dist / relative).resolve()
        if not candidate.is_relative_to(dist) or not candidate.is_file():
            return None
    except (ValueError, OSError):  # a NUL in the path, or a name the filesystem refuses
        return None
    return candidate


def mount_spa(app: FastAPI, dist: Path | None = None) -> bool:
    """Adds the `/app` routes when the build exists; returns whether it did."""
    root = (dist or DEFAULT_DIST).resolve()
    index = root / "index.html"
    if not index.is_file():
        return False

    @app.api_route(SPA_PREFIX, methods=["GET", "HEAD"], include_in_schema=False)
    def bare() -> Response:
        return RedirectResponse(SPA_PREFIX + "/", status_code=307)

    @app.api_route(SPA_PREFIX + "/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def serve(path: str) -> Response:
        found = _file_in(root, path) if path else None
        if found is not None:
            immutable = found.is_relative_to(root / "assets")
            return FileResponse(
                found, headers={"Cache-Control": _IMMUTABLE if immutable else "no-cache"}
            )
        if "." in path.rsplit("/", 1)[-1]:
            return Response(status_code=404)  # a missing asset is a 404, not the app shell
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return True
