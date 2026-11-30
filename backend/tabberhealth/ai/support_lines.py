"""Which country's help lines to give.

A household setting (Setting "support_lines"), and all of them until it's set:
a browser's language says little about where someone is, and a phone set to
US English in India must not be told only about 988.

Numbers checked on the official sites on 2026-11-06: poisonhelp.hrsa.gov
(1-800-222-1222), aiims.edu's National Poisons Information Centre (1800 116 117)
and nhs.uk (111). The crisis lines are checked as in web's Support.tsx. Re-check
them before each release.
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from ..models import Setting

COUNTRIES = ("US", "IN", "UK")
CRISIS = {"US": "call or text 988 in the US", "IN": "Tele-MANAS 14416 in India", "UK": "Samaritans 116 123 in the UK and Ireland"}
POISON = {"US": "Poison Help 1-800-222-1222 in the US", "IN": "the National Poisons Information Centre 1800 116 117 in India", "UK": "NHS 111 in the UK"}


def load(db: Session) -> str | None:
    s = db.get(Setting, "support_lines")
    country = s.value.get("country") if s and isinstance(s.value, dict) else None
    return country if country in COUNTRIES else None


def save(db: Session, country: str | None) -> str | None:
    db.merge(Setting(key="support_lines", value={"country": country}))
    db.commit()
    return country


def crisis_lines(country: str | None = None) -> str:
    return ", ".join(CRISIS[c] for c in ((country,) if country else COUNTRIES)) + ", findahelpline.com elsewhere"


def poison_lines(country: str | None = None) -> str:
    return ", ".join(POISON[c] for c in ((country,) if country else COUNTRIES))


# Which known help numbers belong where. A number we don't know is left alone: the number check marks it.
_DIGITS = {"988": "988", "911": "911", "999": "999", "112": "112", "111": "111", "108": "108", "102": "102", "14416": "14416",
           "741741": "741741", "116123": "116 123", "18002221222": "1-800-222-1222", "1800116117": "1800 116 117"}
_BELONG = {"US": {"988", "911", "741741", "18002221222"}, "CA": {"988", "911"}, "UK": {"999", "112", "111", "116123"}, "IE": {"999", "112", "116123"},
           "IN": {"112", "108", "102", "14416", "1800116117"}}
_PLACE = re.compile(r"\b(?:the\s+)?(US|USA|U\.S\.|United States|America|Canada|UK|U\.K\.|United Kingdom|Britain|England|Ireland|India)\b|(भारत|अमेरिका|ब्रिटेन)", re.I)
_PLACE_CODE = {"us": "US", "usa": "US", "u.s.": "US", "united states": "US", "america": "US", "canada": "CA", "uk": "UK", "u.k.": "UK", "united kingdom": "UK",
               "britain": "UK", "england": "UK", "ireland": "IE", "india": "IN", "भारत": "IN", "अमेरिका": "US", "ब्रिटेन": "UK"}
_NUMBER = re.compile(r"(?<![\w.])(?:1[ -]?800[ -]?222[ -]?1222|1800[ -]?116[ -]?117|116[ -]?123|14416|741741|988|911|999|112|111|108|102)(?![\w]|\.\d)")
_LINE_LABEL = re.compile(r"^[\s*•-]*(?:in\s+)?(?:the\s+)?(US|USA|United States|Canada|UK|United Kingdom|Ireland|India|भारत|अमेरिका|ब्रिटेन)(?:\s+में)?\W*:", re.I)


def _the_right_line(place: str, poison: bool) -> str:
    code = {"IE": "UK", "CA": "US"}.get(place, place)
    return (POISON if poison else CRISIS)[code]


def correct_help_numbers(text: str) -> tuple[str, list[str]]:
    """Models sometimes put a real help number with the wrong country, such as 988 for the UK. That
    part of the answer is replaced with the right line for that country. Returns the text and what was
    wrong. Only a number and a country named in the same line or clause can be judged."""
    wrong: list[str] = []

    def judge(part: str, place: str) -> bool:
        bad = [n for n in _NUMBER.findall(part) if re.sub(r"\D", "", n) not in _BELONG[place]]
        wrong.extend(f"{n} for {place}" for n in bad)
        return bool(bad)

    lines = []
    for line in text.split("\n"):
        label = _LINE_LABEL.match(line)
        # a line naming one place is about that place throughout; otherwise each clause speaks for itself
        if label and len({_PLACE_CODE[(m.group(1) or m.group(2)).lower()] for m in _PLACE.finditer(line)}) == 1:
            place = _PLACE_CODE[label.group(1).lower()]
            if judge(line, place):
                start = line[:len(line) - len(line.lstrip())]
                line = f"{start}{_the_right_line(place, 'poison' in line.lower())}"
            lines.append(line)
            continue
        parts = re.split(r"(?<=[,;.])\s+|\s+or\s+(?=(?:call|contact|dial)\b)", line)
        for part in parts:
            places = {_PLACE_CODE[(m.group(1) or m.group(2)).lower()] for m in _PLACE.finditer(part)}
            numbers = _NUMBER.findall(part)
            # one place, or one number said to work in each place named ("988 in the US or the UK")
            if len(places) == 1 or (len(places) > 1 and len(numbers) == 1):
                if numbers and [p for p in sorted(places) if judge(part, p)]:
                    end = part[-1] if part[-1] in ",;." else ""
                    poison = "poison" in part.lower()
                    right = dict.fromkeys(_the_right_line(p, poison) for p in sorted(places))
                    line = line.replace(part, ", ".join(right) + end, 1)
        lines.append(line)
    return "\n".join(lines), wrong
