"""Ask: conversations about one person's record."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import problems
from ..ai import privacy, providers
from ..ai.chat import answer
from ..ai.llm import LLMConfig, LLMError, load_config
from ..ai.safety import needs_help
from ..auth import audit, current_account, require_person
from ..db import get_db
from ..models import Account, Chat, ChatMessage, Grant, Role

router = APIRouter(prefix="/api/people/{pid}/chats")


def _chat(db: Session, acc: Account, pid: uuid.UUID, cid: uuid.UUID) -> Chat:
    require_person(db, acc, pid)
    c = db.get(Chat, cid)
    if not c or c.person_id != pid or c.account_id != acc.id:
        raise HTTPException(404, "No such conversation")
    return c


def _msg(m: ChatMessage) -> dict:
    return {"id": str(m.id), "role": m.role, "content": m.content, "meta": m.meta or {}, "at": m.created_at.isoformat()}


@router.get("")
def list_chats(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid)
    cs = db.scalars(select(Chat).where(Chat.person_id == pid, Chat.account_id == acc.id).order_by(Chat.created_at.desc()).limit(50))
    return {"chats": [{"id": str(c.id), "title": c.title, "at": c.created_at.isoformat()} for c in cs]}


@router.get("/ai")
def which_ai(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Which AIs this person's questions can go to, and the household's privacy settings."""
    require_person(db, acc, pid)
    p = privacy.load(db)
    main, helper = load_config(db), load_config(db, "helper")
    return {"main": _ai(main), "helper": _ai(helper) if helper.enabled else None,
            "hide_identity": p["hide_identity"], "confirm": _needs_confirm(db, main, "main")}


@router.get("/{cid}")
def get_chat(pid: uuid.UUID, cid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    c = _chat(db, acc, pid, cid)
    return {"id": str(c.id), "title": c.title, "messages": [_msg(m) for m in c.messages]}


@router.delete("/{cid}")
def delete_chat(pid: uuid.UUID, cid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    db.delete(_chat(db, acc, pid, cid))
    db.commit()
    return {"ok": True}


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    chat_id: uuid.UUID | None = None
    context: str | None = None  # e.g. "marker:ldl" from the page the question was asked on
    use: Literal["main", "helper"] = "main"  # the household's AI, or the cloud AI kept for one-off questions
    confirmed: bool = False  # the person saw what goes out and chose to send it


def _ai(cfg: LLMConfig) -> dict | None:
    if not cfg.enabled:
        return None
    p = providers.get(cfg.provider)
    return {"provider": p.name if p else "Your own server", "model": cfg.model, "outside": privacy.outside(cfg)}


def _needs_confirm(db: Session, cfg: LLMConfig, use: str) -> bool:
    """A question for the one-off cloud AI is always confirmed; one for the
    household's AI when it's outside the house, unless the household turned that off."""
    return privacy.outside(cfg) and (use == "helper" or privacy.load(db)["confirm"])


class HelpIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


@router.post("/help")
def help_note(pid: uuid.UUID, body: HelpIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Which help note goes beside this question. No AI is involved and nothing
    is kept, so the note can show at once, whatever then happens to the question."""
    require_person(db, acc, pid)
    return {"kind": needs_help(body.question)}


@router.post("/preview")
def preview(pid: uuid.UUID, body: AskIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """What would leave the house if this question were sent: shown before sending."""
    person = require_person(db, acc, pid)
    cfg = load_config(db, body.use)
    if not cfg.enabled:
        raise HTTPException(409, "That AI isn't connected.")
    hide = privacy.load(db)["hide_identity"]
    shield = privacy.Shield(db, person, acc) if hide else None
    return {"ai": _ai(cfg), "hide_identity": hide, "confirm": _needs_confirm(db, cfg, body.use),
            "question": shield.text(body.question, typed=True) if shield else body.question,
            "about": shield.describe() if shield else person.full_name or person.name,
            "withheld": ["names, birth date and age", "labs and doctors", "contact details and record numbers",
                         "journal notes, cycle records, scan reports and document text"] if shield else ["journal notes, cycle records, scan reports and document text"]}


@router.post("")
def ask(pid: uuid.UUID, body: AskIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    person = require_person(db, acc, pid)
    cfg = load_config(db, body.use)
    if not cfg.enabled:
        raise HTTPException(409, "Connect an AI in Settings first. Everything else works without one."
                            if body.use == "main" else "The cloud AI for one-off questions isn't connected.")
    if _needs_confirm(db, cfg, body.use) and not body.confirmed:
        raise HTTPException(428, "This question would go to an AI outside your network. Confirm it first.")
    outside = privacy.outside(cfg)
    shield = privacy.Shield(db, person, acc) if outside and privacy.load(db)["hide_identity"] else None
    if body.chat_id:
        chat = _chat(db, acc, pid, body.chat_id)
    else:
        chat = Chat(person_id=pid, account_id=acc.id, title=body.question[:80])
        db.add(chat)
        db.flush()
    g = db.get(Grant, (acc.id, pid))
    sensitive = bool(g and (g.role == Role.self_ or g.share_sensitive))
    q = body.question
    if body.context and body.context.startswith("marker:"):
        q = f"(Asked from the {body.context[7:]} page.) {q}"
    started = time.monotonic()
    try:
        out = answer(db, cfg, chat, person, q, sensitive, shield=shield, outside=outside,
                     provider_name=(_ai(cfg) or {}).get("provider", ""))
    except LLMError as e:
        which = "the cloud AI for one-off questions" if body.use == "helper" else "the AI"
        problems.record("ai_unreachable", f"While answering a question with {which} on {problems.when()}: {problems.llm_reason(e)}")
        # The reason, which can hold the AI's address or its raw reply, goes to the admin under Settings -> Health.
        raise HTTPException(502, "TabberHealth couldn’t reach the AI just now, so there’s no answer. Try again in a moment.") from e
    out["meta"]["seconds"] = round(time.monotonic() - started, 1)
    problems.resolve("ai_unreachable")
    if outside:
        audit(db, acc, pid, "ai.sent", provider=(_ai(cfg) or {}).get("provider", ""), identity="hidden" if shield else "included")
    now = datetime.now(UTC)
    user = ChatMessage(chat_id=chat.id, role="user", content=body.question, created_at=now)
    db.add(user)
    db.flush()
    bot = ChatMessage(chat_id=chat.id, role="assistant", content=out["content"], meta=out["meta"],
                      created_at=now + timedelta(milliseconds=1))
    db.add(bot)
    db.commit()
    return {"chat_id": str(chat.id), "message": _msg(bot), "question": _msg(user)}
