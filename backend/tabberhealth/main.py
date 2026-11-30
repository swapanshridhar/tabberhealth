"""The web app: JSON API under /api, the built web UI everywhere else."""

from __future__ import annotations

import logging
from html import escape as html_escape
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, logs
from .api import (
    ask,
    care,
    connections,
    doctors,
    exercise,
    health,
    mail,
    paperwork,
    people,
    phone,
    quick,
    recordings,
    records,
    reminders,
    scans,
    session,
    system,
)
from .config import get_settings

WEB_DIST = Path(__file__).parent / "web"  # filled by the Docker build

logs.setup()


class _NoSignInCodes(logging.Filter):
    """The address a connection's sign-in comes back to carries a one-time code: the log gets the path alone."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and args[2].startswith("/api/connect/"):
            record.args = (*args[:2], args[2].split("?", 1)[0], *args[3:])
        return True


logging.getLogger("uvicorn.access").addFilter(_NoSignInCodes())


def _announce_setup() -> None:
    """Print the setup code while there is no account yet."""
    from sqlalchemy import func, select

    from . import setupcode
    from .db import session_factory
    from .models import Account

    try:
        with session_factory()() as db:
            if not db.scalar(select(func.count(Account.id))):
                setupcode.announce()
    except Exception:  # noqa: BLE001 - the database may not be ready; the wizard still works
        pass


# Inline styles: React's style attributes, and the terms page's own <style>. No object-src 'none': it can blank
# Chrome's viewer for a report's PDF, and default-src 'self' already covers it.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "media-src 'self' blob:; font-src 'self' data:; connect-src 'self' blob:; worker-src 'self'; frame-src 'self' blob:; "
       "base-uri 'self'; form-action 'self'; frame-ancestors 'self'")


def _index() -> str:
    """The page, with the link preview's image at its whole address when this server knows its own (some apps that
    show a preview of a shared link don't follow one that starts with /)."""
    html = (WEB_DIST / "index.html").read_text()
    base = html_escape(get_settings().public_url.rstrip("/"), quote=True)
    return html.replace('content="/og-image.png"', f'content="{base}/og-image.png"') if base else html


def create_app() -> FastAPI:
    from contextlib import asynccontextmanager

    from . import mcp_server

    mcp_app = mcp_server.mcp_asgi()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        _announce_setup()
        async with mcp_server.server.session_manager.run():
            yield

    # The API's docs page loads Swagger from a CDN, so it's only there in development: see CSP below.
    app = FastAPI(title="TabberHealth", version=__version__, docs_url="/api/docs" if get_settings().dev else None,
                  openapi_url="/api/openapi.json",
                  redoc_url=None, lifespan=lifespan)
    for r in (system.router, system.metrics_router, session.router, people.router, reminders.router, phone.router, records.router, health.router,
              recordings.router, scans.router, ask.router, paperwork.router, care.router, exercise.router, connections.router, doctors.router, quick.router, mail.router,
              mcp_server.router):
        app.include_router(r)
    app.mount("/mcp", mcp_app)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(self), camera=(self)")
        if not get_settings().dev and not resp.headers.get("content-type", "").startswith("application/pdf"):
            # (not on a report's PDF: it would stop the browser's own viewer showing it)
            # The page loads and sends only to this server: a bug or a bad dependency can't send a record elsewhere.
            resp.headers.setdefault("Content-Security-Policy", CSP)
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.post("/share", include_in_schema=False)
    def share_missed_service_worker() -> RedirectResponse:
        # Android's share sheet posts here, and the service worker (web/public/sw.js) normally catches it.
        # Reaching the server means it wasn't running, so say so rather than show an error. The body isn't
        # read, and nothing is kept: only the service worker keeps a file, and only the page sends one.
        return RedirectResponse("/share?lost=1", status_code=303)

    if WEB_DIST.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            f = WEB_DIST / path
            if path and f.is_file() and WEB_DIST in f.resolve().parents:
                return FileResponse(f)
            return HTMLResponse(_index(), headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
