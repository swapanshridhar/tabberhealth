"""The words on a paper: a PDF's own text, or Tesseract on this server for a photo or a scanned page. Used for search,
and on an insurance card to fill in what it prints (card.py, by rules). Never an AI, and nothing here looks for lab
values: that's what Records is for."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy.orm import Session

from ..models import Paper, PaperFile
from . import card, pdf, storage

log = logging.getLogger("tabberhealth.paperwork")
MAX_TEXT = 100_000


def read_text(db: Session, file_id: uuid.UUID) -> None:
    f = db.get(PaperFile, file_id)
    if not f or f.text_status != "queued":
        return  # gone, or read already
    data = storage.read(f.sha256)
    try:
        if f.mime == "application/pdf":
            pages, _ = pdf.texts_with_ocr(data)
            text = "\n\f\n".join(pages)
        elif f.mime.startswith("image/") and pdf.tesseract_available():
            from .pipeline import _to_png

            text = pdf.ocr_image(_to_png(data))
        else:
            text = ""
    except Exception:  # a broken file: it stays findable by its title and notes
        log.exception("couldn't read the words on a paper")
        f.text_status = "failed"
        db.commit()
        return
    text = text.strip()
    f.text = text[:MAX_TEXT] or None
    f.text_status = "done" if text else "none"
    db.commit()
    paper = db.get(Paper, f.paper_id)
    if paper and paper.kind == "insurance" and not any(x.text_status == "queued" for x in paper.files):
        fill_card(db, paper)
        db.commit()


DEFAULT_TITLE = "Insurance card"
COVERAGE_NAME = {"medical": "medical", "dental": "dental", "vision": "vision", "pharmacy": "pharmacy"}


def fill_card(db: Session, paper: Paper) -> list[str]:
    """What the card's pictures print, into the fields still empty. Something typed is never replaced. The fields
    filled are marked, for someone to check against the pictures."""
    from ..api.paperwork import DETAILS

    found = card.read([f.text or "" for f in paper.files])
    filled = []
    for k, v in found.items():
        if k in DETAILS and not getattr(paper, k):
            setattr(paper, k, v[:200])
            filled.append(k)
    if not paper.coverage and found.get("coverage"):
        paper.coverage = found["coverage"]
    # The start date was today's by default: the card's own "effective" date says better.
    if found.get("effective") and paper.created_at and paper.dated_on and abs((paper.dated_on - paper.created_at.date()).days) <= 1:
        from datetime import date

        eff = date.fromisoformat(found["effective"])
        if not paper.expires_on or eff <= paper.expires_on:
            paper.dated_on = eff
            filled.append("dated_on")
    if paper.title == DEFAULT_TITLE and paper.insurer:
        paper.title = f"{paper.insurer} {COVERAGE_NAME.get(paper.coverage or 'medical', 'medical')} card"[:200]
    if filled:
        paper.read_fields = sorted(set(paper.read_fields or []) | set(filled))
        paper.details_checked_at = None
    return filled
