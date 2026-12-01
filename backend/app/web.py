"""Serve the built single-page app from the API process (one service, one origin).

* /assets/*   hashed Vite bundles: long-lived, immutable cache.
* /<file>     other files at the root of the build (favicon.svg): short cache.
* anything else under GET: index.html (no-cache) so client-side routes such as
  /flakiness?range=90d or /executions/runs/42 load on a hard refresh.

Backend prefixes never fall back to HTML: an unknown /api/... path is a JSON 404, and /docs or
/openapi.json (disabled in production) are JSON 404s too.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

# Paths owned by the backend. A GET under one of these that matched no route is a real 404.
BACKEND_PREFIXES = ("/api", "/auth", "/sync", "/admin", "/health", "/docs", "/redoc", "/openapi.json")

IMMUTABLE = "public, max-age=31536000, immutable"
NO_CACHE = "no-cache"
SHORT_CACHE = "public, max-age=3600"


def static_dir() -> Path | None:
    """STATIC_DIR (the production image sets it), or backend/static when present."""
    configured = os.environ.get("STATIC_DIR")
    path = Path(configured) if configured else Path(__file__).resolve().parent.parent / "static"
    return path if (path / "index.html").is_file() else None


def is_backend_path(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in BACKEND_PREFIXES)


class ImmutableStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = IMMUTABLE
        return response


def mount_spa(app: FastAPI, root: Path) -> None:
    """Register AFTER every API router: the catch-all route must come last."""
    index = root / "index.html"
    assets = root / "assets"
    if assets.is_dir():
        # Matches /assets/<file> only; the Asset Building page (/assets) falls through to index.html.
        app.mount("/assets", ImmutableStaticFiles(directory=assets), name="static-assets")
    root_files = {p.name for p in root.iterdir() if p.is_file() and p.name != "index.html"}

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(full_path: str, request: Request) -> Response:
        path = "/" + full_path
        if is_backend_path(path):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        if full_path in root_files:
            return FileResponse(root / full_path, headers={"Cache-Control": SHORT_CACHE})
        return FileResponse(index, media_type="text/html", headers={"Cache-Control": NO_CACHE})
