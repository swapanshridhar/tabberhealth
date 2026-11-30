"""Recording a visit: the browser's audio becomes words on the visit, and the household's AI suggests follow-ups.

1. The browser records (iPhone Safari gives MP4/AAC, the others WebM/Opus) or someone chooses a recording, and
   it's uploaded. It waits in data_dir/visit-audio, which no backup includes.
2. A background job turns it into 16 kHz mono PCM with ffmpeg and sends it to the Wyoming speech-to-text server
   at TABBERHEALTH_STT_URL (faster-whisper), and nowhere else. The words are saved on the visit, sealed.
3. The audio is deleted once it's transcribed, and when the job is given up on after its last try. It's never kept.
4. The household's AI suggests follow-ups, reminders and questions from the words, if it's on this network: what
   was said at a visit doesn't leave the house. Nothing is added until someone ticks it.

The speech-to-text server is often a shared GPU box, so transcriptions run strictly one at a time, whatever
number of workers there are: a Postgres advisory lock is held for each one, and a job that can't have it goes
back in the queue (jobs.Busy).
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from . import house, problems, wyoming
from .config import get_settings
from .db import engine
from .jobs import Busy, as_uuid, handler
from .models import Account, Question, Reminder, Visit, VisitRecording

log = logging.getLogger("tabberhealth.visit_audio")

KIND = "transcribe_visit"
MAX_SECONDS = 60 * 60
MAX_BYTES = 200 * 1024 * 1024  # an hour at 256 kbit/s, more than any phone records speech at, with room to spare
LOCK = 0x7468_7374  # the advisory lock for "the speech-to-text server is in use"
PCM_PER_SECOND = wyoming.RATE * wyoming.WIDTH * wyoming.CHANNELS
TRANSCRIPT_MAX = 200_000
SUGGESTIONS_MAX = 20
KINDS = ("followup", "reminder", "question")

NOT_SET_UP = "Recording a visit isn't set up on this server."


class Unusable(Exception):
    """This recording can't become words, and trying again won't change that. The message is for the visit page."""


# ---------------------------------------------------------------- where things are


def audio_dir() -> Path:
    return get_settings().data_dir / "visit-audio"


def audio_path(rec_id: uuid.UUID | str) -> Path:
    return audio_dir() / str(rec_id)


def remove_audio(rec_id: uuid.UUID | str) -> None:
    for p in (audio_path(rec_id), audio_path(f"{rec_id}.part")):
        p.unlink(missing_ok=True)


def stt_address() -> tuple[str, int] | None:
    return wyoming.parse_url(get_settings().stt_url)


def stt_state() -> dict:
    """Whether recording can be offered, and if not, why, in words for the visit page."""
    url = get_settings().stt_url.strip()
    if not url:
        return {"ready": False, "note": NOT_SET_UP}
    where = stt_address()
    if not where:
        return {"ready": False, "note": NOT_SET_UP + " The speech-to-text address it's been given isn't one TabberHealth can use."}
    from .ai.providers import is_local_url

    local = is_local_url(f"tcp://{where[0]}:{where[1]}")
    if local is None:
        return {"ready": False, "note": NOT_SET_UP + " Its speech-to-text server couldn't be found from this server."}
    if local is False:
        # Wyoming isn't encrypted, and what's said at a visit doesn't leave the house.
        return {"ready": False, "note": NOT_SET_UP + " Its speech-to-text server isn't on this network, so recordings aren't sent to it."}
    return {"ready": True, "note": None}


# ---------------------------------------------------------------- one at a time


@contextmanager
def one_at_a_time() -> Iterator[None]:
    """Hold the speech-to-text server for one transcription, or raise Busy if another has it. On its own connection,
    so the job's commits don't let it go; a worker that dies lets it go with its connection."""
    with engine().connect() as c:
        got = c.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK}).scalar()
        c.commit()
        if not got:
            raise Busy()
        try:
            yield
        finally:
            c.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK})
            c.commit()


# ---------------------------------------------------------------- the job


def to_pcm(path: Path) -> bytes:
    """Any recording a browser makes, as 16-bit 16 kHz mono PCM, cut a little past the longest allowed so a longer
    one can be told apart without holding all of it."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise Unusable("This server can't read recordings: ffmpeg isn't installed.")
    try:
        out = subprocess.run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(path), "-t", str(MAX_SECONDS + 2),
                              "-vn", "-ac", "1", "-ar", str(wyoming.RATE), "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"],
                             capture_output=True, timeout=900, check=False)
    except subprocess.TimeoutExpired as e:
        raise Unusable("This recording took too long to read.") from e
    if out.returncode != 0 or not out.stdout:
        raise Unusable("This recording couldn't be read. Try recording again, or choose another file.")
    return out.stdout


def _fail(db: Session, rec: VisitRecording, message: str) -> None:
    rec.status, rec.error = "failed", message
    db.commit()
    remove_audio(rec.id)


@handler(KIND, give_up=lambda db, payload: give_up(db, payload))
def transcribe_job(db: Session, payload: dict) -> None:
    rec_id = as_uuid(payload["recording_id"])
    rec = db.get(VisitRecording, rec_id)
    if not rec or rec.status in ("done", "failed"):
        remove_audio(rec_id)  # the visit was deleted, or it's already been dealt with
        return
    if rec.seconds is not None and not audio_path(rec.id).exists():
        rec.status = "done"  # its words were saved before the worker stopped; only the suggestions were missed
        db.commit()
        return
    with one_at_a_time():
        rec.status, rec.error = "working", None
        db.commit()
        try:
            where = stt_address()
            if not where or not stt_state()["ready"]:
                raise Unusable(stt_state()["note"] or NOT_SET_UP)
            if not audio_path(rec.id).exists():
                raise Unusable("The recording didn't arrive whole. Record it again.")
            pcm = to_pcm(audio_path(rec.id))
            seconds = len(pcm) // PCM_PER_SECOND
            if seconds > MAX_SECONDS:
                raise Unusable("This recording is longer than 60 minutes. Record up to an hour at a time.")
            if seconds < 1:
                raise Unusable("This recording has no sound in it.")
            # To the address just checked, so the name can't have moved outside since (house.py)
            try:
                ip = house.pinned(*where, house.never)[0]
            except house.Refused as e:
                raise Unusable(NOT_SET_UP + " Its speech-to-text server isn't on this network, so recordings aren't sent to it.") from e
            except house.NotFound as e:
                raise wyoming.WyomingError(str(e)) from e
            words = asyncio.run(wyoming.transcribe(pcm, ip, where[1])).text
        except Unusable as e:
            _fail(db, rec, str(e))
            return
        except wyoming.WyomingError:
            # Tried again in a while (jobs.run_one), and given up on after the last try (give_up).
            rec.status, rec.error = "queued", "The speech-to-text server didn't answer. TabberHealth will try again in a minute or two."
            db.commit()
            raise
        if not words:
            rec.seconds = seconds
            _fail(db, rec, "The speech-to-text server heard no words in this recording.")
            return
        v = db.get(Visit, rec.visit_id)
        if not v:
            remove_audio(rec.id)
            return
        v.transcript = ((v.transcript.rstrip() + "\n\n") if v.transcript and v.transcript.strip() else "") + words
        v.transcript = v.transcript[:TRANSCRIPT_MAX]
        rec.seconds = seconds
        db.commit()  # the words are safe before anything else happens
        remove_audio(rec.id)
        problems.resolve("stt_unreachable")
    # The server is free for the next recording while the AI reads this one. The recording shows as done once
    # there are suggestions too, so the visit page, which watches it, shows both.
    try:
        refresh_suggestions(db, v)
    except Exception:
        log.exception("suggesting follow-ups from a visit recording failed")
        db.rollback()
        save_suggestions(db, v, {"status": "failed", "note": "Suggestions couldn't be made this time. Try again in a moment.", "items": []})
    rec.status, rec.error = "done", None
    db.commit()


def give_up(db: Session, payload: dict) -> None:
    """The last try failed: the audio goes, and the visit page says so."""
    rec_id = as_uuid(payload["recording_id"])
    remove_audio(rec_id)
    rec = db.get(VisitRecording, rec_id)
    if rec and rec.status not in ("done", "failed"):
        rec.status = "failed"
        rec.error = ("TabberHealth couldn't get this recording transcribed after three tries, so it was deleted. "
                     "Whoever runs the server can check the speech-to-text server, then record again.")
    problems.record("stt_unreachable", f"A visit recording couldn't be transcribed on {problems.when()}: the speech-to-text "
                                       "server at TABBERHEALTH_STT_URL didn't answer. The recording was deleted.", alert=False)


def sweep(db: Session) -> None:
    """Audio left behind: an upload that never finished, or a recording whose visit was deleted while it waited."""
    root = audio_dir()
    if not root.exists():
        return
    waiting = {str(i) for i in db.scalars(select(VisitRecording.id).where(VisitRecording.status.in_(["queued", "working"])))}
    for f in root.iterdir():
        name = f.name.removesuffix(".part")
        if (name not in waiting or f.name.endswith(".part")) and time.time() - f.stat().st_mtime > 3600:
            f.unlink(missing_ok=True)


def recording(r: VisitRecording) -> dict:
    return {"id": str(r.id), "status": r.status, "error": r.error, "seconds": r.seconds, "size": r.size,
            "created_at": r.created_at.isoformat() if r.created_at else None}


# ---------------------------------------------------------------- suggestions


SYSTEM = (
    "You read the words of a doctor's visit, as a speech-to-text program wrote them down, so some words may be wrong. "
    "List only what was said that the patient should come back to: a follow-up the doctor asked for (a repeat test, "
    "a referral, another appointment), a reminder to do something by a date, or a question to ask next time. "
    "Use only what was said. Never add advice, never diagnose, never make up a date: in_days is how many days after "
    "the visit it was said to happen, or null if no time was said. Short plain sentences, in the words of the visit. "
    "If nothing like that was said, return no items."
)
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["kind", "text", "in_days"],
        "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "text": {"type": "string"},
                       "in_days": {"type": ["integer", "null"]}}}}},
}


def load_suggestions(v: Visit) -> dict | None:
    if not v.suggestions:
        return None
    try:
        out = json.loads(v.suggestions)
    except (TypeError, ValueError):
        return None
    return out if isinstance(out, dict) else None


def save_suggestions(db: Session, v: Visit, s: dict) -> None:
    v.suggestions = json.dumps(s)
    db.commit()


def refresh_suggestions(db: Session, v: Visit) -> dict:
    """Ask again, from the words as they are now. What was already added stays listed as added."""
    added = [i for i in (load_suggestions(v) or {}).get("items", []) if i.get("added")]
    fresh = suggest(db, v)
    fresh["items"] = added + fresh["items"]
    save_suggestions(db, v, fresh)
    return fresh


def suggest(db: Session, v: Visit) -> dict:
    """What the household's AI suggests from the transcript, or why there's nothing."""
    from .ai import privacy
    from .ai.llm import LLM, LLMError, load_config

    cfg = load_config(db)  # with TABBERHEALTH_AI_LOCAL_ONLY, one outside the network isn't loaded at all
    if not cfg.enabled:
        return {"status": "no_ai", "note": "Connect an AI in Settings and it can suggest follow-ups from what was said. "
                                          "You can add them yourself from the words below.", "items": []}
    if privacy.outside(cfg):
        return {"status": "outside", "note": "Your AI is outside your network, so what was said at the visit isn't sent to it. "
                                            "Add follow-ups yourself from the words below.", "items": []}
    words = (v.transcript or "").strip()
    if not words:
        return {"status": "empty", "note": None, "items": []}
    day = v.at.astimezone().date()
    asked = f"The visit was on {day.isoformat()}" + (f", {v.specialty}" if v.specialty else "") + ".\n\nWhat was said:\n" + words[:48_000]
    try:
        out = LLM(cfg).json([{"role": "system", "content": SYSTEM}, {"role": "user", "content": asked}], SCHEMA, max_tokens=2048)
    except LLMError as e:
        problems.record("ai_unreachable", f"While suggesting follow-ups from a visit recording on {problems.when()}: {problems.llm_reason(e)}")
        return {"status": "failed", "note": "The AI couldn't be reached just now, so there are no suggestions. Try again in a moment.", "items": []}
    problems.resolve("ai_unreachable")
    return {"status": "done", "note": None, "items": _clean(out, day)}


def _clean(out: dict, day: date) -> list[dict]:
    items, seen = [], set()
    for x in (out.get("items") if isinstance(out, dict) else None) or []:
        if not isinstance(x, dict) or x.get("kind") not in KINDS:
            continue
        words = " ".join(str(x.get("text") or "").split())[:300]
        if not words or (x["kind"], words.lower()) in seen:
            continue
        seen.add((x["kind"], words.lower()))
        n = x.get("in_days")
        due = (day + timedelta(days=n)).isoformat() if isinstance(n, int) and 0 < n <= 3650 and x["kind"] != "question" else None
        items.append({"id": uuid.uuid4().hex[:12], "kind": x["kind"], "text": words, "due_on": due, "added": False})
        if len(items) >= SUGGESTIONS_MAX:
            break
    return items


def add_ticked(db: Session, acc: Account, v: Visit, picks: list[dict]) -> dict:
    """Add the suggestions someone ticked, with any words or date they changed, as the follow-ups, reminders and
    questions the app already has. Only these: an unticked one is never added."""
    from .auth import audit

    s = load_suggestions(v) or {"items": []}
    by_id = {i["id"]: i for i in s.get("items", [])}
    made = {"followups": 0, "reminders": 0, "questions": 0}
    followups = [dict(f) for f in v.followups or []]
    for pick in picks:
        item = by_id.get(pick["id"])
        if not item or item.get("added"):
            continue
        words = " ".join((pick.get("text") or item["text"]).split())[:300]
        due = pick.get("due_on") if "due_on" in pick else item.get("due_on")
        if not words:
            continue
        if item["kind"] == "followup":
            f = {"text": words, "due_on": due, "analyte": None, "from_recording": True}
            if due:
                r = Reminder(person_id=v.person_id, text=words, due_on=date.fromisoformat(due))
                db.add(r)
                db.flush()
                f["reminder_id"] = str(r.id)
            followups.append(f)
            made["followups"] += 1
        elif item["kind"] == "reminder":
            if not due:
                raise ValueError("A reminder needs a date")
            db.add(Reminder(person_id=v.person_id, text=words, due_on=date.fromisoformat(due)))
            made["reminders"] += 1
        else:
            db.add(Question(person_id=v.person_id, text=words, source=f"Visit with {v.provider}"[:200]))
            made["questions"] += 1
        item.update({"text": words, "due_on": due, "added": True})
    v.followups = followups
    flag_modified(v, "followups")
    v.suggestions = json.dumps(s)
    if any(made.values()):
        audit(db, acc, v.person_id, "visit.suggestions_added", **made)
    db.commit()
    return made
