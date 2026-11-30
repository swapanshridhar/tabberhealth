"""Cycle tracking: what someone has logged, and the plain arithmetic on it.

Lengths and the next date are averages of what was logged, nothing more. TabberHealth
works out no fertile days and nothing about whether someone could be pregnant:
that would be used as contraception or as advice, and it's neither.
"""

from __future__ import annotations

import statistics
from datetime import date, timedelta

from .meds import iso
from .models import Period

LAST_CYCLES = 6  # recent ones say more than old ones
LIKELY_CYCLE = range(10, 91)  # a longer gap is more likely periods that weren't logged
OPEN_DAYS = 10  # a period with no end logged counts as over after this


def lengths(periods: list[Period]) -> list[int]:
    """Days between the starts of periods, most recent last."""
    starts = sorted(p.started_on for p in periods)
    return [n for a, b in zip(starts, starts[1:], strict=False) if (n := (b - a).days) in LIKELY_CYCLE][-LAST_CYCLES:]


def summary(periods: list[Period], today: date) -> dict:
    ordered = sorted(periods, key=lambda p: p.started_on)
    last = ordered[-1] if ordered else None
    ls = lengths(ordered)
    out: dict = {"cycles": len(ls), "usual": None, "shortest": None, "longest": None, "next_from": None, "next_to": None,
                 "last_started": iso(last.started_on) if last else None,
                 "ongoing": bool(last and last.started_on <= today and not last.ended_on and (today - last.started_on).days < OPEN_DAYS)}
    if len(ls) >= 2:
        out.update(usual=round(statistics.median(ls)), shortest=min(ls), longest=max(ls))
        out.update(next_from=iso(last.started_on + timedelta(days=min(ls))), next_to=iso(last.started_on + timedelta(days=max(ls))))
    return out


def serialize(p: Period) -> dict:
    return {"id": str(p.id), "started_on": iso(p.started_on), "ended_on": iso(p.ended_on), "flow": p.flow, "note": p.note}
