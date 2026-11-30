"""Quick entry: a sentence someone typed ("BP 128/82 this morning", "headache since lunch, took paracetamol") read into
the entries the app already has: a reading, a note in the journal, a dose taken. Nothing is saved here. The page shows
what was read, the person ticks what's right and changes what isn't, and each ticked one is added the usual way, so
the same checks apply as when it's typed into its own form.

The household's AI reads it when there's one on this network. Without one, or with one outside the network (what
someone types about their health isn't sent out of the house), readings in the usual shapes are still found, and the
rest is kept as a note."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import calc, problems
from .meds import active_on
from .models import Medication, Person

MOST = 500  # characters read: a sentence or two, not a diary
OLDEST = timedelta(days=60)  # a time read as further back than this is more likely misread than meant

# What can be typed, in the unit it's kept in, and the units read into it.
UNITS = {
    "weight": "kg", "bp": "mmHg", "heart_rate": "bpm", "glucose_home": "mg/dL", "temperature": "°C", "spo2": "%",
    "body_fat": "%", "waist": "cm", "height": "cm", "sleep": "h", "steps": "steps",
}
_SAME = {"weight": {"kg", "lb"}, "waist": {"cm", "in"}, "height": {"cm", "in"}}  # kept as typed: the charts convert


def _unit(metric: str, value: float, unit: str | None) -> tuple[float, str] | None:
    """A value in the unit it's kept in (or one the charts convert), or None if the unit can't be read."""
    u = (unit or "").strip().lower().replace("°", "").replace("º", "")
    u = {"kgs": "kg", "kilo": "kg", "kilos": "kg", "lbs": "lb", "pound": "lb", "pounds": "lb", "inch": "in", "inches": "in",
         "mg/dl": "mg/dL", "mmol/l": "mmol/L", "mmol": "mmol/L", "hours": "h", "hrs": "h", "hr": "h", "c": "°C",
         "f": "°F", "celsius": "°C", "fahrenheit": "°F"}.get(u, u)
    if metric in _SAME:
        if not u:
            return value, UNITS[metric]
        return (value, u) if u in _SAME[metric] else None
    if metric == "temperature":
        if u == "°F" or (not u and value > 50):
            return round((value - 32) * 5 / 9, 1), "°C"
        return (value, "°C") if u in ("", "°C") else None
    if metric == "glucose_home":
        if u == "mmol/L" or (not u and value < 35):
            return round(value * 18.016), "mg/dL"
        return (value, "mg/dL") if u in ("", "mg/dL") else None
    return value, UNITS[metric]


def _when(text: str | None, now: datetime) -> datetime:
    """A time the AI gave, on this server's clock, or now if it gave none or one that can't be right."""
    try:
        at = datetime.fromisoformat(str(text)) if text else None
    except ValueError:
        at = None
    if at is None:
        return now
    at = at.astimezone() if at.tzinfo else at.replace(tzinfo=now.tzinfo)
    return at if now - OLDEST <= at <= now + timedelta(minutes=5) else now


def _reading(metric, value, value2, unit, at: datetime) -> dict | None:
    if metric not in UNITS or not isinstance(value, int | float):
        return None
    kept = _unit(metric, float(value), unit)
    if not kept:
        return None
    v, u = kept
    v2 = float(value2) if metric == "bp" and isinstance(value2, int | float) else None
    if metric == "bp" and v2 is None:
        return None
    base = calc.in_unit(metric, v, u, UNITS[metric])
    if base is None or not calc.possible(metric, base, v2):
        return None
    return {"id": uuid.uuid4().hex[:12], "kind": "reading", "metric": metric, "value": v, "value2": v2, "unit": u,
            "context": None, "at": at.isoformat()}


def _note(text: str, at: datetime, severity=None) -> dict:
    sev = severity if isinstance(severity, int) and 1 <= severity <= 10 else None
    return {"id": uuid.uuid4().hex[:12], "kind": "note", "text": " ".join(text.split())[:MOST], "severity": sev, "at": at.isoformat()}


def _slot(m: Medication, at: datetime) -> str:
    """The dose a taken medicine was: the scheduled time nearest to when it was taken, or "any" if it's as needed."""
    if not m.times:
        return "any"
    mins = at.hour * 60 + at.minute
    return min(m.times, key=lambda t: abs(int(t[:2]) * 60 + int(t[3:]) - mins))


def _dose(meds: list[Medication], name, at: datetime) -> dict | None:
    words = " ".join(str(name or "").lower().split())
    if not words:
        return None
    for m in meds:
        mine = m.name.lower()
        if words == mine or words in mine.split() or mine in words or (m.brand and m.brand.lower() in words):
            return {"id": uuid.uuid4().hex[:12], "kind": "dose", "medication_id": str(m.id), "name": m.name,
                    "slot": _slot(m, at), "day": at.date().isoformat(), "at": at.isoformat()}
    return None


# ---------------------------------------------------------------- without the AI

_TIMES = [  # said once, they set the time of everything in the sentence
    (re.compile(r"\bthis morning\b", re.I), lambda now: now.replace(hour=8, minute=0)),
    (re.compile(r"\b(?:at )?lunch(?:time)?\b", re.I), lambda now: now.replace(hour=13, minute=0)),
    (re.compile(r"\bthis evening\b|\btonight\b", re.I), lambda now: now.replace(hour=19, minute=0)),
    (re.compile(r"\blast night\b", re.I), lambda now: (now - timedelta(days=1)).replace(hour=22, minute=0)),
    (re.compile(r"\byesterday\b", re.I), lambda now: now - timedelta(days=1)),
]
_NUM = r"(\d{1,3}(?:\.\d{1,2})?)"
_RULES = [
    ("bp", re.compile(r"\b(?:bp|blood pressure)?\s*(\d{2,3})\s*/\s*(\d{2,3})\b", re.I), True),
    ("weight", re.compile(rf"\b(?:weight|weigh(?:ed)?)?\s*{_NUM}\s*(kgs?|kilos?|lbs?|pounds?)\b", re.I), False),
    ("temperature", re.compile(rf"\b(?:temp(?:erature)?|fever)\D{{0,6}}{_NUM}\s*°?\s*(c|f)?\b", re.I), False),
    ("glucose_home", re.compile(rf"\b(?:sugar|glucose)\D{{0,12}}{_NUM}\s*(mg/dl|mmol/l|mmol)?", re.I), False),
    ("heart_rate", re.compile(r"\b(?:pulse|heart rate|hr)\D{0,4}(\d{2,3})\b", re.I), False),
    ("spo2", re.compile(r"\b(?:spo2|sp02|oxygen|o2)\D{0,8}(\d{2,3})\s*%?", re.I), False),
]
_HOW = [  # how a reading was taken, when the sentence says so (calc.VITAL_CONTEXT)
    ("glucose_home", "timing", "fasting", re.compile(r"\bfasting\b", re.I)),
    ("glucose_home", "timing", "after_meal", re.compile(r"\bafter (?:a |my )?(?:meal|food|eating|lunch|dinner|breakfast)\b", re.I)),
    ("glucose_home", "timing", "before_meal", re.compile(r"\bbefore (?:a |my )?(?:meal|food|eating|lunch|dinner|breakfast)\b", re.I)),
    ("glucose_home", "timing", "bedtime", re.compile(r"\b(?:at )?bedtime\b", re.I)),
    ("bp", "position", "sitting", re.compile(r"\bsitting\b", re.I)),
    ("bp", "position", "standing", re.compile(r"\bstanding\b", re.I)),
    ("bp", "position", "lying", re.compile(r"\blying(?: down)?\b", re.I)),
    ("weight", "morning", True, re.compile(r"\bthis morning\b|\bfirst thing\b", re.I)),
]


def _how(items: list[dict], text: str) -> str:
    """Notes the sentence makes about how a reading was taken, put on that reading; the words left over."""
    for metric, key, value, pattern in _HOW:
        r = next((i for i in items if i["kind"] == "reading" and i["metric"] == metric), None)
        if r and pattern.search(text):
            r["context"] = calc.clean_context(metric, {**(r.get("context") or {}), key: value})
            text = pattern.sub(" ", text)
    return text


_FILLER = re.compile(r"\b(?:and|my|was|is|at|the|a|of|this|today|morning|evening|night|last|yesterday|bp|blood|pressure|"
                     r"weight|weighed|temp|temperature|sugar|glucose|pulse|heart|rate|hr|oxygen|spo2|kg|kgs|lb|lbs|mg/dl|"
                     r"mmol|reading|readings|took|taken)\b|[\d.,/%°:;-]+", re.I)


def by_rules(text: str, now: datetime, meds: list[Medication]) -> list[dict]:
    at = now
    for pattern, at_of in _TIMES:
        if pattern.search(text):
            at = min(at_of(now), now)
            break
    items, left = [], text
    for metric, pattern, two in _RULES:
        m = pattern.search(left)
        if not m:
            continue
        if two:
            r = _reading(metric, int(m.group(1)), int(m.group(2)), "mmHg", at)
        elif metric in ("heart_rate", "spo2"):
            r = _reading(metric, int(m.group(1)), None, None, at)
        else:
            r = _reading(metric, float(m.group(1)), None, m.group(2), at)
        if r:
            items.append(r)
            left = left[:m.start()] + " " + left[m.end():]
    for m in meds:  # one of their own medicines, by name, is a dose taken
        found = re.search(rf"\b{re.escape(m.name)}\b", left, re.I)
        if found and (d := _dose([m], m.name, at)):
            items.append(d)
            left = left[:found.start()] + " " + left[found.end():]
    left = _how(items, left)
    for pattern, _ in _TIMES:
        left = pattern.sub(" ", left)
    if len(re.findall(r"[^\W\d_]{2,}", _FILLER.sub(" ", left))) >= 1:  # more than readings: keep the words as a note
        items.append(_note(text, at))
    return items


# ---------------------------------------------------------------- with the AI

SYSTEM = (
    "You turn one short thing a person typed about their health into entries for their health record. Use only what "
    "is written: never guess a number, never add advice, never diagnose, never say what a value means. Kinds: "
    "'reading' for a measurement with a number (metric is one of: " + ", ".join(UNITS) + "; bp has value as the top "
    "number and value2 as the bottom one; unit as written, or null); 'dose' for a medicine they say they took (medicine "
    "as they wrote it); 'note' for anything else worth keeping, such as a symptom, in their own words, short, with "
    "severity 1 to 10 only if they gave one. when is the local date and time it happened, YYYY-MM-DDTHH:MM, worked out "
    "from what they wrote and the time now ('this morning' is 08:00, 'lunch' 13:00, 'last night' 22:00 the day before), "
    "or null if they didn't say. Nothing in the future. If nothing in it is any of these, return no items."
)
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["kind", "metric", "value", "value2", "unit", "medicine", "text", "severity", "when"],
        "properties": {
            "kind": {"type": "string", "enum": ["reading", "dose", "note"]},
            "metric": {"type": ["string", "null"], "enum": [*UNITS, None]},
            "value": {"type": ["number", "null"]}, "value2": {"type": ["number", "null"]},
            "unit": {"type": ["string", "null"]}, "medicine": {"type": ["string", "null"]},
            "text": {"type": ["string", "null"]}, "severity": {"type": ["integer", "null"]},
            "when": {"type": ["string", "null"]},
        }}}},
}


def _from_ai(out: dict, meds: list[Medication], now: datetime) -> list[dict]:
    items = []
    for x in (out.get("items") if isinstance(out, dict) else None) or []:
        if not isinstance(x, dict):
            continue
        at = _when(x.get("when"), now)
        if x.get("kind") == "reading":
            r = _reading(x.get("metric"), x.get("value"), x.get("value2"), x.get("unit"), at)
        elif x.get("kind") == "dose":
            r = _dose(meds, x.get("medicine"), at)
            if not r and str(x.get("medicine") or "").strip():  # not one of their medicines: kept in their words
                r = _note(f"Took {' '.join(str(x['medicine']).split())}", at)
        elif x.get("kind") == "note" and str(x.get("text") or "").strip():
            r = _note(str(x["text"]), at, x.get("severity"))
        else:
            r = None
        if r and not any(_same(r, i) for i in items):
            items.append(r)
    return items[:12]


def _same(a: dict, b: dict) -> bool:
    keys = {"reading": ("metric", "value", "value2"), "dose": ("medication_id",), "note": ("text",)}[a["kind"]]
    return a["kind"] == b["kind"] and all(a.get(k) == b.get(k) for k in keys)


def read(db: Session, person: Person, text: str, now: datetime | None = None) -> dict:
    """What a sentence holds, for someone to tick: {source, note, items}. Nothing is saved."""
    from .ai import privacy
    from .ai.llm import LLM, LLMError, load_config

    now = (now or datetime.now()).astimezone().replace(second=0, microsecond=0)
    text = " ".join((text or "").split())[:MOST]
    if not text:
        return {"source": "rules", "note": None, "items": []}
    cfg = load_config(db)
    today = date.today()
    meds = [m for m in db.scalars(select(Medication).where(Medication.person_id == person.id)) if active_on(m, today)]
    why = None
    if not cfg.enabled:
        why = None  # nothing to say: readings in the usual shapes are found all the same
    elif privacy.outside(cfg):
        why = "Your AI is outside your network, so what you type isn’t sent to it. Readings are still picked out."
    else:
        asked = (f"Now: {now.strftime('%A %Y-%m-%dT%H:%M')}. Their medicines: "
                 f"{', '.join(m.name for m in meds) or 'none listed'}.\n\nWhat they typed:\n{text}")
        try:
            out = LLM(cfg).json([{"role": "system", "content": SYSTEM}, {"role": "user", "content": asked}], SCHEMA, max_tokens=1024)
        except LLMError as e:
            problems.record("ai_unreachable", f"While reading a quick entry on {problems.when()}: {problems.llm_reason(e)}")
            why = "The AI couldn’t be reached just now. Readings are still picked out."
        else:
            problems.resolve("ai_unreachable")
            items = _from_ai(out, meds, now)
            _how(items, text)
            return {"source": "ai", "note": None if items else "Nothing to add was found in that.", "items": items}
    items = by_rules(text, now, meds)
    return {"source": "rules", "note": why or (None if items else "Nothing to add was found in that."), "items": items}
