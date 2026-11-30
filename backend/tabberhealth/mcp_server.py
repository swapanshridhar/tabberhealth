"""Read-only MCP server, so other AI clients (Open WebUI, an agent) can ask
about one person's record with the same tools TabberHealth's own chat uses.

Each token is tied to one account and one person and is shown once.
Off until someone creates a token: POST /api/people/{pid}/mcp-tokens (see
docs/install.md, "Other AI clients").
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from . import calc, sections
from .ai.tools import SECTION_OF, Tools
from .auth import current_account, note_view, require_person
from .db import get_db, session_factory
from .models import Account, Grant, Person, Role, Setting

router = APIRouter(prefix="/api/people/{pid}/mcp-tokens")
_scope: contextvars.ContextVar[tuple[uuid.UUID, uuid.UUID] | None] = contextvars.ContextVar("tabberhealth_mcp", default=None)


def _tokens(db: Session) -> dict:
    s = db.get(Setting, "mcp_tokens")
    return dict(s.value) if s and isinstance(s.value, dict) else {}


@router.get("")
def list_tokens(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid)
    return {"tokens": [{"id": k[:8], "name": v["name"], "created": v["created"]} for k, v in _tokens(db).items()
                       if v["account_id"] == str(acc.id) and v["person_id"] == str(pid)]}


@router.post("")
def create_token(pid: uuid.UUID, name: str = "AI client", db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid)
    token = "kc_" + secrets.token_urlsafe(32)
    t = _tokens(db)
    t[hashlib.sha256(token.encode()).hexdigest()] = {"account_id": str(acc.id), "person_id": str(pid), "name": name[:60],
                                                     "created": datetime.now(UTC).isoformat()}
    db.merge(Setting(key="mcp_tokens", value=t))
    db.commit()
    return {"token": token, "url": "/mcp/", "note": "Shown once. It can read this person's record, nothing else."}


@router.delete("/{tid}")
def delete_token(pid: uuid.UUID, tid: str, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    t = {k: v for k, v in _tokens(db).items() if not (k.startswith(tid) and v["account_id"] == str(acc.id))}
    db.merge(Setting(key="mcp_tokens", value=t))
    db.commit()
    return {"ok": True}


class _Server(MCPServer):
    """Lists a switched-on section's tools only (ai/tools.py SECTION_OF); Tools.run refuses the others too."""

    async def list_tools(self):
        tools = await super().list_tools()
        hidden = set(SECTION_OF)
        if hidden:
            with session_factory()() as db:
                hidden -= {name for name, sec in SECTION_OF.items() if sections.is_on(db, sec)}
        return [t for t in tools if t.name not in hidden]


server = _Server(
    "TabberHealth",
    instructions="Read-only tools over one person's health record in TabberHealth. Values are confirmed results in standard units. "
                 "This is decision support: do not diagnose or advise on doses.",
)


def _run(tool: str, **args) -> str:
    sc = _scope.get()
    if not sc:
        raise PermissionError("not authorised")
    account_id, person_id = sc
    with session_factory()() as db:
        person = db.get(Person, person_id)
        g = db.get(Grant, (account_id, person_id))
        if not person or not g or g.role == Role.emergency:
            raise PermissionError("not authorised")
        note_view(account_id, person_id, "mcp.read")  # another AI tool read the record: it shows in Activity
        out = Tools(db, person, sensitive=g.role == Role.self_ or g.share_sensitive).run(tool, {k: v for k, v in args.items() if v is not None})
        return json.dumps(out, default=str)


@server.tool(description="Latest value, status and trend of every lab marker on file.")
def labs_overview() -> str:
    return _run("labs_overview")


@server.tool(description="Every confirmed result of one marker (slug such as ldl, hba1c, tsh) over time.")
def lab_series(analyte: str, since: str | None = None) -> str:
    return _run("lab_series", analyte=analyte, since=since)


@server.tool(description="Medicines and supplements with start and stop dates; optionally only those active on a date (YYYY-MM-DD).")
def medications(active_on: str | None = None) -> str:
    return _run("medications", active_on=active_on)


@server.tool(description="Average of each marker before and after a date (YYYY-MM-DD), e.g. when a medicine started.")
def compare_periods(pivot: str) -> str:
    return _run("compare_periods", pivot=pivot)


@server.tool(description="Summary of a body reading over recent days: " + ", ".join(calc.VITAL_METRICS) + ".")
def vitals_summary(metric: str, days: int = 180) -> str:
    return _run("vitals_summary", metric=metric, days=days)


@server.tool(description="Conditions, allergies, vaccinations, procedures and family history.")
def profile() -> str:
    return _run("profile")


@server.tool(description="Past and upcoming doctor visits.")
def visits() -> str:
    return _run("visits")


@server.tool(description="Exercise logged: each workout's kind, date, minutes, distance and effort, and minutes per week. Only while the household has Exercise switched on.")
def exercise(days: int = 90) -> str:
    return _run("exercise", days=days)


class TokenGate:
    """Bearer token in, (account, person) into a context variable for the tools."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        auth = dict(scope.get("headers") or []).get(b"authorization", b"").decode()
        token = auth.removeprefix("Bearer ").strip()
        found = None
        if token:
            with session_factory()() as db:
                v = _tokens(db).get(hashlib.sha256(token.encode()).hexdigest())
                if v:
                    found = (uuid.UUID(v["account_id"]), uuid.UUID(v["person_id"]))
        if not found:
            await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b'{"error":"A TabberHealth MCP token is required."}'})
            return
        tok = _scope.set(found)
        try:
            await self.app(scope, receive, send)
        finally:
            _scope.reset(tok)


def mcp_asgi() -> ASGIApp:
    # The library's DNS-rebinding guard only lets localhost in, which would refuse every client on the
    # network. It protects servers without sign-in; here every request needs a token a browser page can't add.
    no_guard = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    return TokenGate(server.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True,
                                                transport_security=no_guard))


def check_person(db: Session, acc: Account, pid: uuid.UUID) -> None:
    if not require_person(db, acc, pid):
        raise HTTPException(404)
