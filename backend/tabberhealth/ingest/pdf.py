"""PDF text, page images, and OCR when a page has no text."""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pypdfium2 as pdfium

# pdfium isn't thread-safe, and the web server answers on several threads: two pictures of a two-page PDF drawn at once,
# or one drawn while the worker reads another, could bring the whole process down. Every use takes this, one at a time.
PDFIUM = threading.RLock()
from pypdf import PdfReader

MIN_TEXT_CHARS = 40  # below this a page is treated as scanned


def _page_text(page) -> str:
    """Text of one page with table rows kept on one line.

    Lab reports are tables of absolutely positioned cells; pypdf's plain mode
    puts every cell on its own line, which hides "name value unit range" rows
    from the rule reader. Layout mode keeps rows together; long runs of
    spaces are shortened so the text stays small for the AI.
    """
    try:
        raw = page.extract_text(extraction_mode="layout") or ""
    except Exception:  # unusual fonts or broken content streams
        return page.extract_text() or ""
    out: list[str] = []
    for ln in raw.splitlines():
        ln = re.sub(r" {3,}", "   ", ln.rstrip())
        if ln or (out and out[-1]):
            out.append(ln)
    return "\n".join(out).strip("\n")


def page_texts(data: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(data))
    return [_page_text(p) for p in reader.pages]


def page_count(data: bytes) -> int:
    return len(PdfReader(io.BytesIO(data)).pages)


def render_page(data: bytes, index: int, scale: float = 2.0) -> bytes:
    with PDFIUM:
        pdf = pdfium.PdfDocument(data)
        try:
            page = pdf[index]
            img = page.render(scale=scale).to_pil()
        finally:
            pdf.close()
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def ocr_image(png: bytes) -> str:
    """OCR one image with the local Tesseract binary (bundled in the image)."""
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "page.png"
        src.write_bytes(png)
        out = subprocess.run(
            ["tesseract", str(src), "stdout", "--psm", "6"],
            capture_output=True, timeout=120, check=False,
        )
        return out.stdout.decode("utf-8", "replace")


def texts_with_ocr(data: bytes) -> tuple[list[str], str]:
    """Page texts, OCRing pages without a text layer. Returns (texts, method)."""
    texts = page_texts(data)
    method = "text"
    for i, t in enumerate(texts):
        if len(t.strip()) < MIN_TEXT_CHARS and tesseract_available():
            texts[i] = ocr_image(render_page(data, i))
            method = "ocr"
    return texts, method


def locate_rows(data: bytes, wants: list[tuple[int, str, str | None]]) -> list[dict | None]:
    with PDFIUM:
        return _locate_rows(data, wants)


def _locate_rows(data: bytes, wants: list[tuple[int, str, str | None]]) -> list[dict | None]:
    """Where each (page, printed name, printed value) sits on its page.

    Returns {top, height} as fractions of the page height for every row found
    in the PDF's text layer, or None (scans and photos have no text layer;
    the review screen then shows an estimate). Prefers the occurrence of the
    name that has its value on the same line.
    """
    out: list[dict | None] = [None] * len(wants)
    try:
        pdf = pdfium.PdfDocument(data)
    except Exception:
        return out
    try:
        pages: dict[int, tuple] = {}
        for i, (page_no, name, value) in enumerate(wants):
            if not page_no or not name or not (0 < page_no <= len(pdf)):
                continue
            if page_no not in pages:
                pg = pdf[page_no - 1]
                pages[page_no] = (pg, pg.get_textpage(), pg.get_size()[1])
            _pg, tp, height = pages[page_no]

            def boxes(text: str, tp=tp) -> list[tuple[float, float]]:
                found = []
                s = tp.search(text, match_case=False)
                while (m := s.get_next()) is not None:
                    idx, count = m
                    ys = [tp.get_charbox(idx + k) for k in range(count)]
                    found.append((min(b[1] for b in ys), max(b[3] for b in ys)))
                    if len(found) > 8:
                        break
                return found

            names = boxes(name.strip()[:60])
            if not names:
                continue
            best = names[0]
            if value:
                vals = boxes(value)
                for nb in names:
                    if any(vb[0] < nb[1] and vb[1] > nb[0] for vb in vals):
                        best = nb
                        break
            bottom, top = best
            pad = (top - bottom) * 0.35
            out[i] = {"top": max(0.0, (height - top - pad) / height), "height": min(1.0, (top - bottom + 2 * pad) / height)}
    finally:
        pdf.close()
    return out
