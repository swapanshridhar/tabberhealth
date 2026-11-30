"""Check every number and date in an AI answer against what the tools returned.

Numbers that match a looked-up value are "verified"; numbers that are known
guideline thresholds are "guideline"; anything else is "unverified" and the
app marks it. Years and small counts are ignored. Full dates (2026-10-28,
October 28, 2026, 28 Oct 2026) must be dates the record holds, or today:
a model that guesses when a medicine started gets the dates marked, even
though the averages a tool computed around the guess are real numbers.

Two kinds of number aren't record values, so they aren't called unverified.
Help lines and emergency numbers are left out, because telling someone in
crisis to doubt 988 does harm. Numbers the person gave are "yours": the app
says they came from the person, not that they match the record.
"""

from __future__ import annotations

import json
import re
from datetime import date

GUIDELINE = {6.5, 6.4, 5.7, 5.6, 100, 130, 160, 190, 200, 240, 150, 40, 50, 70, 55, 90, 60, 30, 126, 140, 120, 80, 25, 18.5, 0.5, 4.0, 0.4, 3.0, 1.0}
NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(\s?%)?")
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
# "October 28", "28 Oct", "28th of October": a day of the month, not a value
WRITTEN_DAY = re.compile(rf"{MONTH}\s+$|^(?:st|nd|rd|th)?(?:\s+of)?\s+{MONTH}", re.I)
# Known numbers only, so a made-up help line is still marked, and only where the
# words around them say to call, so a made-up lab value of 112 is still marked too.
HELPLINE = re.compile(r"(?<![\w.])(?:1[ -]?800[ -]?222[ -]?1222|1800[ -]?116[ -]?117|988|911|999|112|111|108|14416|116[ -]?123)(?!\w|\.\d)")
CALL_WORDS = re.compile(r"\b(?:call(?:ing)?|text(?:ing)?|dial(?:ing)?|ring(?:ing)?|phon(?:e|ing)|reach out|contact(?:ing)?"
                        r"|helpline|lifeline|hotline|emergency|crisis|poisons?"
                        r"|samaritans|tele-?manas)\b", re.I)
NAMED_AFTER = re.compile(r"[\s(*]*(?:suicide|crisis|lifeline|helpline|hotline|emergency)\b", re.I)
NEXT_IN_LIST = re.compile(r"\s*(?:in\s+[^.,;!?\n]{0,25})?,?\s*(?:(?:or|and)\s+)?$", re.I)  # "911 in the US, 999 in the UK"
ALL_DAY = re.compile(r"(?<![\w.])24(?:\s?/\s?7|[- ]hours?\b)", re.I)  # "open 24/7"
UNIT_AFTER = re.compile(r"\s*(?:%|/|mg|mmol|ng|pg|mcg|iu|miu|u/|g/|nmol|pmol|umol|µ)", re.I)


ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _numbers_in(obj) -> set[float]:
    out: set[float] = set()
    text = re.sub(r"\d{4}-\d{2}-\d{2}(T[\d:.+\-Z]*)?", " ", json.dumps(obj, default=str))
    for m in re.finditer(r"-?\d+(?:\.\d+)?", text):
        try:
            v = float(m.group())
            out.add(round(abs(v), 4))
        except ValueError:
            pass
    return out


MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_M = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATES = re.compile(rf"(\d{{4}})-(\d{{2}})-(\d{{2}})|{_M}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})"
                   rf"|(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_M},?\s+(\d{{4}})", re.I)


def dates_in(text: str) -> list[tuple[str, date]]:
    """Full dates in a text, as printed and as dates."""
    out = []
    for m in DATES.finditer(text):
        try:
            if m.group(1):
                d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            elif m.group(4):
                d = date(int(m.group(6)), MONTHS[m.group(4).lower()[:3]], int(m.group(5)))
            else:
                d = date(int(m.group(9)), MONTHS[m.group(8).lower()[:3]], int(m.group(7)))
        except ValueError:
            continue
        out.append((m.group(0), d))
    return out


def _dates_known(obj) -> set[date]:
    """Dates the record holds, from tool outputs. A tool's "pivot" is left out:
    it is the date the model asked about, not one the record holds."""
    if isinstance(obj, dict):
        return set().union(*(_dates_known(v) for k, v in obj.items() if k != "pivot")) if obj else set()
    if isinstance(obj, list):
        return set().union(*(_dates_known(v) for v in obj)) if obj else set()
    return {d for _, d in dates_in(str(obj))} if isinstance(obj, str) else set()


def _without_helplines(answer: str) -> str:
    """The answer with help line numbers blanked out, in place."""
    last = -1  # where the last help line ended

    def blank(m: re.Match) -> str:
        nonlocal last
        after = answer[m.end():m.end() + 30]
        if UNIT_AFTER.match(after):
            return m.group()
        clause = re.split(r"[.;!?\n]|,\s", answer[max(0, m.start() - 60):m.start()])[-1]
        if not (CALL_WORDS.search(clause) or NAMED_AFTER.match(after)
                or (last >= 0 and NEXT_IN_LIST.match(answer[last:m.start()]))):
            return m.group()
        last = m.end()
        return " " * len(m.group())

    return ALL_DAY.sub(lambda m: " " * len(m.group()), HELPLINE.sub(blank, answer))


def check(answer: str, tool_outputs: list, today: date | None = None, said: str = "") -> dict:
    """`said` is what the person typed in this conversation."""
    known = set()
    for o in tool_outputs:
        known |= _numbers_in(o)
    theirs = {float(m.group(1).replace(",", "")) for m in NUM.finditer(said)}
    verified, guideline, unverified, yours = [], [], [], []
    in_dates = [d.span() for d in ISO_DATE.finditer(answer)]
    for m in NUM.finditer(_without_helplines(answer)):
        raw = m.group(1)
        v = float(raw.replace(",", ""))
        is_pct = bool(m.group(2))
        if 1900 <= v <= 2100 and not is_pct and "." not in raw:
            continue  # a year
        if any(a <= m.start() and m.end() <= b for a, b in in_dates):
            continue  # part of a date
        if v < 32 and "." not in raw and (WRITTEN_DAY.search(answer[max(0, m.start() - 12):m.start()])
                                          or WRITTEN_DAY.search(answer[m.end():m.end() + 14])):
            continue  # a written date: "October 28", "28 Oct"
        if v <= 12 and "." not in raw and not is_pct:
            continue  # small counts: "3 results", "2 rises"
        def near(k: float, v: float = v, raw: str = raw) -> bool:
            if abs(v - k) <= max(0.051, abs(k) * 0.005):
                return True
            # a rounded figure: "38%" for 37.9
            return "." not in raw and abs(k) >= 10 and v == round(k)
        if any(near(k) for k in known):
            verified.append(raw)
        elif v in GUIDELINE:
            guideline.append(raw)
        elif v in theirs:
            yours.append(raw)
        else:
            unverified.append(raw)
    known_dates = set().union(*(_dates_known(o) for o in tool_outputs)) if tool_outputs else set()
    known_dates.add(today or date.today())
    known_dates |= {d for _, d in dates_in(said)}  # "no result on 1 June 2025" answers the person's own question
    dates_unverified = [raw for raw, d in dates_in(answer) if d not in known_dates]
    return {"verified": verified, "guideline": guideline, "unverified": unverified, "yours": yours,
            "dates_unverified": dates_unverified}
