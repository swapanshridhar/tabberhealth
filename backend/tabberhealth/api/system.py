"""First-run setup, settings, catalog, health of the install."""

from __future__ import annotations

import re
import shutil
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__, notify, problems, sections, setupcode
from ..ai import privacy, providers, support_lines
from ..ai.llm import DEFAULTS as LLM_DEFAULTS
from ..ai.llm import LLMConfig, load_config, save_config, test_connection
from ..analytes import catalog
from ..auth import (
    admin_account,
    audit,
    current_account,
    hash_password,
    login_limiter,
    optional_account,
    start_session,
)
from ..backup import backup_settings, list_backups, save_backup_settings
from ..config import get_settings
from ..db import get_db
from ..ingest.rules import clean_names
from ..jobs import enqueue, pending_count
from ..models import Account, Grant, Person, Role, Setting

router = APIRouter(prefix="/api")
Slot = Literal["main", "helper"]  # the household's AI, or the cloud AI kept for one-off questions


@router.get("/state")
def state(db: Session = Depends(get_db), account: Account | None = Depends(optional_account)) -> dict:
    has_accounts = db.scalar(select(func.count(Account.id))) > 0
    s = get_settings()
    return {
        "version": __version__,
        "setup_complete": has_accounts,
        "setup_code_required": not has_accounts,
        "signed_in": account is not None,
        "oidc": bool(s.oidc_issuer and s.oidc_client_id),
        "oidc_name": s.oidc_name,
        "source_url": source_url(s),
    }


def source_url(s) -> str:
    """Where this version's source is: the commit the image was built from, when it knows it and the source is on
    GitHub; otherwise the project itself."""
    if re.fullmatch(r"[0-9a-f]{7,40}", s.commit) and urlsplit(s.source_url).hostname == "github.com":
        return f"{s.source_url.rstrip('/')}/tree/{s.commit}"
    return s.source_url


class SetupIn(BaseModel):
    setup_code: str = ""
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=200)
    full_name: str | None = None
    other_names: list[str] = []
    birth_date: date | None = None
    sex: str | None = None


@router.post("/setup")
def setup(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    if db.scalar(select(func.count(Account.id))) > 0:
        raise HTTPException(409, "TabberHealth is already set up")
    key = "setup:" + (request.client.host if request.client else "?")
    if login_limiter.blocked(key):
        raise HTTPException(429, "Too many tries. Wait 15 minutes and try again.")
    if not setupcode.check(body.setup_code):
        login_limiter.failed(key)
        raise HTTPException(403, "That setup code isn’t right. It’s printed in TabberHealth’s log when it starts "
                                 "(docker logs tabberhealth), or run: docker exec tabberhealth tabberhealth setup-code")
    acc = Account(email=body.email.lower(), display_name=body.name, password_hash=hash_password(body.password), is_admin=True)
    full_name = body.full_name or body.name
    person = Person(name=body.name, full_name=full_name, other_names=clean_names(body.other_names, full_name),
                    birth_date=body.birth_date, sex=body.sex)
    db.add_all([acc, person])
    db.flush()
    db.add(Grant(account_id=acc.id, person_id=person.id, role=Role.self_))
    db.commit()
    setupcode.done()
    start_session(db, acc, response, secure=request.url.scheme == "https")
    return {"ok": True, "person_id": str(person.id)}


@router.get("/catalog")
def get_catalog() -> dict:
    cat = catalog()
    return {
        "systems": cat.systems,
        "analytes": [{"slug": a.slug, "name": a.name, "common": a.common, "system": a.system, "unit": a.unit,
                      "about": a.about} for a in cat.analytes.values()],
    }


# ---------------------------------------------------------------- settings (admin)


class LLMIn(BaseModel):
    provider: str = ""
    base_url: str = ""
    api_key: str | None = None  # None keeps the stored key, for the same provider and address only
    headers: dict[str, str] | None = None  # None keeps the stored headers, likewise
    model: str = ""
    vision_model: str = ""
    supports_tools: bool | None = None  # from a Test just run with these settings
    quirks: dict = {}
    check: dict = {}  # from a "Check this model" just run with these settings


HEADER_NAME = re.compile(r"^[A-Za-z0-9-]{1,64}$")


def _llm_public(cfg: LLMConfig) -> dict:
    p = providers.get(cfg.provider)
    return {"provider": cfg.provider, "provider_name": p.name if p else "", "base_url": cfg.base_url, "model": cfg.model,
            "vision_model": cfg.vision_model, "has_key": bool(cfg.api_key), "header_names": sorted(cfg.headers or {}),
            "supports_tools": cfg.supports_tools, "enabled": cfg.enabled, "check": cfg.check or None,
            "local": providers.is_local_url(cfg.base_url) if cfg.base_url else None,
            "local_only": get_settings().ai_local_only}


def _llm_from(body: LLMIn, cur: LLMConfig) -> LLMConfig:
    """The settings to test or save. A stored key or header is reused only for
    the provider and address it was given for, so switching from one company
    to another never sends the first one's key to the second."""
    if body.provider and not providers.get(body.provider):
        raise HTTPException(400, "Unknown AI provider.")
    base = body.base_url.strip().rstrip("/")
    if base and not re.match(r"^https?://", base):
        raise HTTPException(400, "The address must start with http:// or https://.")
    same = body.provider == cur.provider and base == cur.base_url.rstrip("/")
    for name, value in (body.headers or {}).items():
        if not HEADER_NAME.match(name) or "\n" in value or "\r" in value:
            raise HTTPException(400, f"“{name}” isn’t a usable header.")
    local = providers.is_local_url(base) if base else True
    if base and get_settings().ai_local_only and local is not True:
        raise HTTPException(400, "This TabberHealth only allows an AI on your own network (TABBERHEALTH_AI_LOCAL_ONLY), "
                                 "and that address isn’t one.")
    if base and local is not True and base.startswith("http://"):
        raise HTTPException(400, "An AI outside your network has to be reached over https, so what’s sent can’t be read "
                                 "on the way.")
    if get_settings().ai_local_only and any(providers.cloud_model(m) for m in (body.model, body.vision_model)):
        raise HTTPException(400, "That model runs on Ollama’s cloud, outside your network, and this TabberHealth only "
                                 "allows an AI on your own network (TABBERHEALTH_AI_LOCAL_ONLY).")
    return LLMConfig(
        provider=body.provider or providers.guess(base), base_url=base,
        api_key=body.api_key if body.api_key is not None else (cur.api_key if same else ""),
        headers=body.headers if body.headers is not None else (cur.headers if same else {}),
        model=body.model.strip(), vision_model=body.vision_model.strip(),
        supports_tools=body.supports_tools, quirks=body.quirks or {},
        check={k: body.check[k] for k in ("verdict", "at", "steps") if k in body.check},
    )


@router.get("/settings")
def get_settings_(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    general = db.get(Setting, "general")
    return {
        "llm": _llm_public(load_config(db)),
        "llm_helper": _llm_public(load_config(db, "helper")),
        "ai_privacy": privacy.load(db),
        "support_lines": support_lines.load(db),
        "backup": backup_settings(db),
        "general": {"ntfy_url": "", "ha_webhook": "", "heartbeat_url": "", "heartbeat_problems": True,
                    **(general.value if general else {})},
        # an address saved before TabberHealth checked them, or that has since moved: messages to it aren't sent
        "general_refused": {f: why for f in ("ntfy_url", "ha_webhook")
                            if (why := notify.refusal(((general.value if general else {}) or {}).get(f) or ""))},
        "heartbeat_from_env": bool(get_settings().heartbeat_url),
        "sections": sections.state(db),
    }


class SectionsIn(BaseModel):
    paperwork: bool | None = None
    exercise: bool | None = None


@router.put("/settings/sections")
def put_sections(body: SectionsIn, db: Session = Depends(get_db), admin: Account = Depends(admin_account)) -> dict:
    """Switch optional sections on or off for the whole household. Off hides them; nothing is deleted."""
    changes = body.model_dump(exclude_none=True)
    out = sections.save(db, changes)
    if changes:
        audit(db, admin, None, "sections.set", **{k: "on" if v else "off" for k, v in changes.items()})
    db.commit()
    return out


class PrivacyIn(BaseModel):
    hide_identity: bool | None = None
    reports: Literal["local", "redacted"] | None = None
    confirm: bool | None = None


@router.put("/settings/ai-privacy")
def put_ai_privacy(body: PrivacyIn, db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    """What an AI outside the house may see; see ai/privacy.py."""
    return privacy.save(db, body.model_dump())


class SupportLinesIn(BaseModel):
    country: Literal["US", "IN", "UK"] | None = None


@router.put("/settings/support-lines")
def put_support_lines(body: SupportLinesIn, db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    """Which country's help lines to give; none set gives them all."""
    return {"country": support_lines.save(db, body.country)}


@router.get("/support-lines")
def get_support_lines(db: Session = Depends(get_db), _: Account = Depends(current_account)) -> dict:
    return {"country": support_lines.load(db)}


@router.get("/settings/llm/providers")
def get_providers(_: Account = Depends(admin_account)) -> dict:
    return {"providers": providers.public(), "local_only": get_settings().ai_local_only}


@router.put("/settings/llm")
def put_llm(body: LLMIn, slot: Slot = "main", db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    cfg = _llm_from(body, load_config(db, slot))
    vals = {k: v for k, v in cfg.__dict__.items() if k in LLM_DEFAULTS}
    return _llm_public(save_config(db, vals, slot))


@router.delete("/settings/llm")
def delete_llm(slot: Slot = "main", db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    """Turn the AI off: forget the address, key, headers and model."""
    return _llm_public(save_config(db, dict(LLM_DEFAULTS), slot))


@router.post("/settings/llm/test")
def post_llm_test(body: LLMIn, slot: Slot = "main", db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    cfg = _llm_from(body, load_config(db, slot))
    if not cfg.base_url:
        raise HTTPException(400, "Enter the AI’s address first.")
    return test_connection(cfg)


class CheckIn(LLMIn):
    step: str


@router.post("/settings/llm/check")
def post_llm_check(body: CheckIn, slot: Slot = "main", db: Session = Depends(get_db),
                   _: Account = Depends(admin_account)) -> dict:
    """One step of "Check this model", on made-up reports and a made-up record."""
    from ..ai.check import STEPS, run_step

    if body.step not in STEPS:
        raise HTTPException(400, "Unknown check step.")
    cfg = _llm_from(body, load_config(db, slot))
    if not cfg.base_url or not cfg.model:
        raise HTTPException(400, "Choose the AI and a model first.")
    return run_step(cfg, body.step)


@router.post("/settings/llm/where")
def post_llm_where(body: LLMIn, _: Account = Depends(admin_account)) -> dict:
    """Whether an address is on this network, for the warning while typing."""
    return {"local": providers.is_local_url(body.base_url.strip()) if body.base_url.strip() else None}


@router.get("/settings/llm/detect")
def detect_llm(_: Account = Depends(admin_account)) -> dict:
    """Look for an Ollama on the usual addresses so the wizard can offer it."""
    import httpx

    from .. import house

    found = []
    for url in ("http://ollama:11434/v1", "http://host.docker.internal:11434/v1", "http://localhost:11434/v1",
                "http://172.17.0.1:11434/v1"):
        try:
            with house.client(house.never, timeout=1.5) as c:
                r = c.get(url + "/models")
            if r.status_code == 200:
                found.append({"base_url": url, "models": sorted(m["id"] for m in r.json().get("data", []))})
        except (httpx.HTTPError, ValueError, KeyError):
            continue
    return {"found": found}


class GeneralIn(BaseModel):
    ntfy_url: str = ""
    ha_webhook: str = ""
    heartbeat_url: str = ""  # a monitor to check in with every few minutes (see heartbeat.py)
    heartbeat_problems: bool = True  # tell it when Settings -> Health lists problems
    checkin_reminder: str = Field(default="", pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")  # "20:00": nudge to check in


def _general(db: Session) -> dict:
    g = db.get(Setting, "general")
    return g.value if g and isinstance(g.value, dict) else {}


@router.put("/settings/general")
def put_general(body: GeneralIn, db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    url = body.heartbeat_url.strip()
    if url and not re.match(r"^https?://", url):
        raise HTTPException(400, "The check-in address must start with http:// or https://.")
    saved = _general(db)
    for field in ("ntfy_url", "ha_webhook"):
        new = getattr(body, field).strip()
        if new and new != saved.get(field) and (why := notify.refusal(new, unknown_ok=True)):
            raise HTTPException(400, why)
    db.merge(Setting(key="general", value=body.model_dump()))
    db.commit()
    return body.model_dump()


@router.post("/settings/heartbeat/test")
def test_heartbeat(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    """Check in now, to see the monitor turn green."""
    from .. import heartbeat

    ok = heartbeat.beat(db, force=True)
    if ok is None:
        raise HTTPException(400, "Set a check-in address first.")
    return {"ok": ok}


class BackupIn(BaseModel):
    passphrase: str | None = Field(default=None, min_length=12)
    recipient: str | None = None  # an age public key, instead of a passphrase
    keep: int = Field(default=14, ge=1, le=365)
    hour: int = Field(default=3, ge=0, le=23)


@router.put("/settings/backup")
def put_backup(body: BackupIn, db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    return save_backup_settings(db, body.model_dump())


@router.post("/backup/run")
def backup_now(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    """Queued for the worker: a large backup takes longer than a web request should."""
    if not backup_settings(db)["configured"]:
        return {"ok": False, "message": "Set a backup passphrase or key first."}
    enqueue(db, "backup", {})
    db.commit()
    return {"ok": True, "queued": True, "message": "Backup started. It appears in the list when it’s done."}


@router.get("/backup")
def backups(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    return {"backups": list_backups(), "settings": backup_settings(db)}


def _outbound(cfg: LLMConfig, general: dict, helper: LLMConfig | None = None) -> str:
    """Everything that leaves this server, and what it carries, in one sentence for Settings -> Health."""
    s = get_settings()
    parts = []
    for c, which in ((cfg, "the AI"), (helper, "the helper AI")):
        if c and c.enabled:
            parts.append(f"{which} outside your network (questions and the values it looks up)" if privacy.outside(c) else
                         f"{which} on your network")
    for field in ("ntfy_url", "ha_webhook"):
        url = general.get(field)
        if url and not notify.refusal(url):
            outside = providers.is_local_url(url) is not True
            parts.append(f"{'ntfy' if field == 'ntfy_url' else 'Home Assistant'} "
                         f"{'outside your network, over https,' if outside else 'on your network'} (names and medicines in reminders)")
    if s.stt_url:
        parts.append("the speech-to-text server on your network (what's said at a recorded visit)")
    if general.get("heartbeat_url") or s.heartbeat_url:
        parts.append("your monitor's check-in address (a check-in and at most a count of problems, nothing about anyone; "
                     "it may be outside your network)")
    if s.oidc_issuer:
        parts.append("your sign-on provider (to sign people in)")
    if s.database_url:
        parts.append("the database it was given")
    from ..connect import net

    if net.available():
        parts.append("the outside services this server is allowed to reach for connections (to sign in and ask for a "
                     "person's own records; nothing about anyone's health is sent)")
    if not parts:
        return "Nothing: TabberHealth makes no outbound connections."
    return "Only " + "; ".join(parts) + "."


@router.get("/usage")
def get_usage(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    """The last 30 days in numbers, for Settings -> Health."""
    from ..usage import usage

    return usage(db)


metrics_router = APIRouter()


@metrics_router.get("/metrics", include_in_schema=False)
def metrics(request: Request, db: Session = Depends(get_db)) -> Response:
    """For Prometheus, Grafana or Uptime Kuma: counts and timings only. Off
    unless TABBERHEALTH_METRICS=1; with TABBERHEALTH_METRICS_TOKEN it needs the token."""
    import hmac

    from ..usage import prometheus

    s = get_settings()
    if not s.metrics:
        raise HTTPException(404, "Not found")
    if s.metrics_token:
        given = request.headers.get("authorization", "").removeprefix("Bearer ").strip() or request.query_params.get("token", "")
        if not hmac.compare_digest(given, s.metrics_token):
            raise HTTPException(401, "A metrics token is required.")
    return Response(prometheus(db), media_type="text/plain; version=0.0.4")


@router.get("/problems")
def get_problems(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    """Problems with the install: open ones first, then the last 30 days."""
    return {"problems": problems.listing(db)}


@router.post("/problems/{kind}/resolve")
def resolve_problems(kind: str, _: Account = Depends(admin_account)) -> dict:
    """Mark problems of a kind as dealt with (they come back if it happens again)."""
    problems.resolve(kind)
    return {"ok": True}


@router.get("/diagnostics")
def diagnostics(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> Response:
    """A file to attach to a bug report: how this install is set up and what has
    gone wrong, with no health data, names, emails, addresses or keys."""
    import json
    import platform
    from datetime import UTC, datetime

    from .. import connect
    from ..connect import net
    from ..models import Document, Job, LabResult

    def counts(model, col):
        return {k: n for k, n in db.execute(select(col, func.count()).select_from(model).group_by(col)).all()}

    s = get_settings()
    main, helper = load_config(db), load_config(db, "helper")
    b = backup_settings(db)
    last = db.get(Setting, "backup_last")
    du = shutil.disk_usage(s.data_dir) if s.data_dir.exists() else None
    general = db.get(Setting, "general")
    g = general.value if general and isinstance(general.value, dict) else {}

    def ai(cfg: LLMConfig) -> dict | None:
        if not cfg.enabled:
            return None
        return {"provider": cfg.provider, "model": cfg.model, "outside": privacy.outside(cfg), "tool_calling": cfg.supports_tools,
                "adjustments": cfg.quirks, "model_check": (cfg.check or {}).get("verdict")}

    out = {
        "tabberhealth": __version__, "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "platform": {"python": platform.python_version(), "system": platform.system(), "machine": platform.machine()},
        "settings": {
            "ai": ai(main), "ai_for_one_off_questions": ai(helper), "ai_privacy": privacy.load(db),
            "ai_local_only": s.ai_local_only, "single_sign_on": bool(s.oidc_issuer), "trust_sso_email": s.oidc_trust_email,
            "public_url_set": bool(s.public_url), "watch_folder": bool(s.watch_dir), "external_database": bool(s.database_url),
            "connections": {"allowed_hosts": len(net.allowed_hosts()), **{k: v["on"] for k, v in connect.load(db).items() if isinstance(v, dict)}},
            "notifications": {"ntfy": bool(g.get("ntfy_url")), "home_assistant": bool(g.get("ha_webhook")),
                              "heartbeat": bool(g.get("heartbeat_url") or s.heartbeat_url)},
            "backups": {"configured": b["configured"], "mode": b["mode"], "keep": b["keep"], "hour": b["hour"],
                        "last": (last.value or {}).get("at") if last else None},
        },
        "counts": {"people": db.scalar(select(func.count(Person.id))), "accounts": db.scalar(select(func.count(Account.id))),
                   "documents": counts(Document, Document.status), "values": counts(LabResult, LabResult.status),
                   "jobs": counts(Job, Job.status)},
        "disk_free_gb": round(du.free / 1e9, 1) if du else None,
        "problems": [{k: v for k, v in p.items() if k != "document_id"} for p in problems.listing(db, days=90)],
    }
    name = f"tabberhealth-diagnostics-{datetime.now(UTC):%Y%m%d}.json"
    return Response(json.dumps(out, indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/health")
def health(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    s = get_settings()
    du = shutil.disk_usage(s.data_dir) if s.data_dir.exists() else None
    cfg = load_config(db)
    return {
        "version": __version__,
        "database": "ok",
        "llm": {"configured": cfg.enabled, "model": cfg.model, "provider": cfg.provider},
        "jobs_pending": pending_count(db),
        "disk_free_gb": round(du.free / 1e9, 1) if du else None,
        "last_backup": (list_backups() or [{}])[0].get("name"),
        "outbound": _outbound(cfg, _general(db), load_config(db, "helper")),
    }
