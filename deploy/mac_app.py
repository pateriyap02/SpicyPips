"""Serve the production website and API on one loopback port for Cloudflare."""

from pathlib import Path
import os
from urllib.parse import urlsplit

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles
from starlette.responses import RedirectResponse

from backend.main import create_app


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


class Website(StaticFiles):
    async def get_response(self, path, scope):
        # Only actual browser routes receive React's entry page. Missing assets,
        # API paths and private files must never receive the website fallback.
        if path in {".", "", "admin", "terminal", "about"}:
            path = "index.html"
        elif path == "api" or path.startswith("api/") or any(
                part.startswith(".") for part in path.split("/")):
            raise HTTPException(404)
        return await super().get_response(path, scope)


def create_hosted_app(directory=DIST):
    if not (directory / "index.html").is_file():
        raise RuntimeError("Build the website first: npm --prefix frontend run build")
    app = create_app()
    public_url = os.environ.get("PUBLIC_APP_URL", "").rstrip("/")
    canonical = urlsplit(public_url)
    if canonical.hostname and not canonical.hostname.startswith("www."):
        @app.middleware("http")
        async def canonical_domain(request, call_next):
            if request.url.hostname == "www." + canonical.hostname:
                return RedirectResponse(str(request.url.replace(
                    scheme="https", netloc=canonical.netloc)), status_code=308)
            return await call_next(request)
    # Keep existing API routes and access checks ahead of the website mount.
    # StaticFiles rejects traversal and symlinks escaping this build directory.
    app.mount("/", Website(directory=directory), name="website")
    return app


app = create_hosted_app()
