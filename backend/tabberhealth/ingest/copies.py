"""Is this report one that's already in the record? A new photo or a fresh download of a report has
different bytes from the first copy, so it's what was read that's compared, not the file.

It only ever asks: the person decides whether to remove the copy or keep both.
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, ImagingStudy, LabResult

SAME_VALUES = 0.8  # of this report's values, how many have to be on the other, with the same date
SAME_WORDS = 0.5  # word runs in common, for a report with no values: OCR of two photos differs a little
SAME_NUMBERS = 0.8  # and its figures: a left foot's report and a right foot's share their words, not their numbers
LOOKED_AT = 300  # earlier reports compared, newest first


def find_copy(db: Session, doc: Document) -> Document | None:
    """The earlier report this one looks like a copy of, if any."""
    if not doc.person_id:
        return None
    mine = _values(db, [doc.id]).get(doc.id, set())
    q = select(Document).where(Document.person_id == doc.person_id, Document.id != doc.id,
                               Document.status.in_(("review", "done")), Document.created_at <= doc.created_at)
    if doc.collected_on:
        q = q.where((Document.collected_on == doc.collected_on) | Document.collected_on.is_(None))
    others = list(db.scalars(q.order_by(Document.created_at.desc()).limit(LOOKED_AT)))
    if not others:
        return None
    if mine:
        theirs = _values(db, [o.id for o in others])
        for o in others:
            if len(mine & theirs.get(o.id, set())) >= SAME_VALUES * len(mine):
                return o
        return None
    text = _text(db, doc)
    if not text:
        return None
    for o in others:
        if o.id in _with_values(db, [o.id]):
            continue  # a report with values isn't a copy of one without
        if same_text(text, _text(db, o)):
            return o
    return None


def same_text(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    wa, wb = _runs(a), _runs(b)
    if not wa or not wb or len(wa & wb) < SAME_WORDS * min(len(wa), len(wb)):
        return False
    na, nb = _numbers(a), _numbers(b)
    if len(na) < 5 or len(nb) < 5:
        return len(wa & wb) >= 0.7 * min(len(wa), len(wb))  # too few figures to go by: the words have to agree more
    return len(na & nb) >= SAME_NUMBERS * min(len(na), len(nb))


def _values(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, set[tuple]]:
    from ..analytes import norm_name

    out: dict[uuid.UUID, set[tuple]] = defaultdict(set)
    rows = db.execute(select(LabResult.document_id, LabResult.analyte, LabResult.printed_name, LabResult.value, LabResult.value_text,
                             LabResult.collected_on).where(LabResult.document_id.in_(ids), LabResult.status != "rejected"))
    for did, analyte, printed, value, text, on in rows:
        said = round(value, 4) if value is not None else (text or "").strip().lower()
        out[did].add((analyte or norm_name(printed), said, on))
    return out


def _with_values(db: Session, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    return set(db.scalars(select(LabResult.document_id).where(LabResult.document_id.in_(ids)).distinct()))


def _text(db: Session, doc: Document) -> str | None:
    study = db.scalar(select(ImagingStudy.report_text).where(ImagingStudy.document_id == doc.id).limit(1))
    return study or doc.text


def _runs(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z]+|\d+(?:\.\d+)?", text.lower())
    return {tuple(words[i:i + 4]) for i in range(max(0, len(words) - 3))}


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))
