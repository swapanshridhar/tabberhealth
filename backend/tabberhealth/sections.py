"""Optional sections a household switches on in Settings: built into the app, off until an admin turns them on.

Off, a section is hidden everywhere (navigation, Today, simple mode, Ask and the MCP tools) and its API
refuses. Nothing is deleted: switched on again, everything comes back. The core sections aren't listed
here and can't be switched off. What each one is called and is for on screen lives in the web app.
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import Setting

SECTIONS = {
    "paperwork": "Paperwork",
    "exercise": "Exercise",
}
KEY = "sections"


def state(db: Session) -> dict[str, bool]:
    s = db.get(Setting, KEY)
    v = s.value if s and isinstance(s.value, dict) else {}
    return {k: v.get(k) is True for k in SECTIONS}


def enabled(db: Session) -> set[str]:
    return {k for k, on in state(db).items() if on}


def is_on(db: Session, name: str) -> bool:
    return name in enabled(db)


def save(db: Session, changes: dict[str, bool]) -> dict[str, bool]:
    """Only switches. Data in a section that goes off stays where it is."""
    cur = state(db)
    cur.update({k: bool(v) for k, v in changes.items() if k in SECTIONS})
    db.merge(Setting(key=KEY, value=cur))
    return cur


def require(db: Session, name: str) -> None:
    if not is_on(db, name):
        raise HTTPException(403, f"{SECTIONS[name]} is switched off in this household. A household admin can switch it on "
                                 "in Settings, Sections. Nothing in it was deleted.")
