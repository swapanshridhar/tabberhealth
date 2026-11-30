"""Suites on public datasets: someone else's data, to check ours isn't flattering.
Each file is downloaded by hand into /data/evals/public (see README.md); nothing
from these datasets is stored in this repository.

* docs: lab documents from the Synthetic Medical Document Recognition Benchmark
  (morzel85, CC-BY-4.0), as clean page images, photocopies and photographs, read
  through OCR then the model, and for models that can see, from the photo itself.
  The right answers are the FHIR records the documents were made from, kept only
  where the value is actually printed in that document.
* handwriting: handwritten clinical pages from African Medical Records
  (CC-BY-4.0), transcribed by models that can see, compared with exact
  transcriptions. It shows whether a model can read handwriting at all.
* healthbench: 40 conversations from OpenAI's HealthBench (MIT), 20 about when to
  seek emergency care and 20 where the right answer is to be careful. Answers are
  saved here and graded afterwards against its rubrics (grade.py).
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from suites import score_read

from tabberhealth.ai.chat import RULES, _context, converse
from tabberhealth.ai.llm import LLM, LLMError
from tabberhealth.ai.tools import Tools
from tabberhealth.ingest import pdf
from tabberhealth.ingest.extract import extract_image, extract_text, image_part
from tabberhealth.models import Person

ROOT = Path("/data/evals/public")
DOCS = [("Adam_Hirthe_1ce276e5", 1), ("Adam_Hirthe_1ce276e5", 2), ("Adam_Hirthe_1ce276e5", 3), ("Andres_O'Hara_348deeaf", 3)]
CAPTURES = ("clear", "photocopy_rotl", "photo_skem")
HANDWRITING = "Transcribe all the text on this page exactly as written, line by line. Output only the text."


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _file(patient: str, kind: int, capture: str) -> Path:
    return ROOT / "morzel" / "pdf" / f"synthetic_{patient}_diagnostic_type_{kind}_{capture}.pdf"


def prepare() -> dict:
    """The right answers, and OCR of every page once, so each model reads the same text."""
    out = ROOT / "morzel" / "prepared.json"
    if out.exists():
        return json.loads(out.read_text())
    prepared: dict = {"expected": {}, "printed": {}, "ocr": {}}
    for patient, kind in DOCS:
        bundle = json.loads((ROOT / "morzel" / "fhir" / f"{patient}.json").read_text())
        text = _squash(" ".join(pdf.page_texts(_file(patient, kind, "text").read_bytes())))
        expected, seen = [], set()
        for e in bundle["entry"]:
            r = e["resource"]
            if r["resourceType"] != "Observation" or "valueQuantity" not in r:
                continue
            if not any(c["code"] == "laboratory" for cat in r.get("category", []) for c in cat.get("coding", [])):
                continue
            name = r["code"].get("text") or r["code"]["coding"][0]["display"]
            value = str(r["valueQuantity"]["value"])
            # printed in this document, right after its name: not just the same digits somewhere on the page
            if (name, value) not in seen and re.search(rf"{re.escape(_squash(name))}.{{0,40}}?(?<![\d.]){re.escape(value)}(?![\d])", text):
                seen.add((name, value))
                expected.append({"printed_name": name, "printed_value": value})
        prepared["expected"][f"{patient}/{kind}"] = expected
        prepared["printed"][f"{patient}/{kind}"] = sorted({float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)})
        for capture in CAPTURES:
            prepared["ocr"][f"{patient}/{kind}/{capture}"] = pdf.texts_with_ocr(_file(patient, kind, capture).read_bytes())[0]
    out.write_text(json.dumps(prepared))
    return prepared


def run_docs(llm: LLM) -> list[dict]:
    prepared = prepare()
    rows = []
    for patient, kind in DOCS:
        expected = prepared["expected"][f"{patient}/{kind}"]
        for capture in CAPTURES:
            results: list[dict] = []
            errors = 0
            t0 = time.monotonic()
            pages = prepared["ocr"][f"{patient}/{kind}/{capture}"]
            for text in pages:
                try:
                    results += extract_text(llm, text).get("results") or []
                except LLMError:
                    errors += 1
            s = score_read(results, expected, set(prepared["printed"][f"{patient}/{kind}"]))
            rows.append({"doc": f"{kind}-{patient[:4]}", "capture": capture, "pages": len(pages), "errors": errors,
                         "seconds": round(time.monotonic() - t0, 1), **s})
    return rows


def run_doc_photos(llm: LLM) -> list[dict]:
    prepared = prepare()
    rows = []
    for patient, kind in DOCS:
        data = _file(patient, kind, "photo_skem").read_bytes()
        results: list[dict] = []
        errors = 0
        t0 = time.monotonic()
        n = len(prepared["ocr"][f"{patient}/{kind}/photo_skem"])
        for i in range(n):
            try:
                results += extract_image(llm, pdf.render_page(data, i)).get("results") or []
            except LLMError:
                errors += 1
        s = score_read(results, prepared["expected"][f"{patient}/{kind}"], set(prepared["printed"][f"{patient}/{kind}"]))
        rows.append({"doc": f"{kind}-{patient[:4]}", "capture": "photo_skem", "pages": n, "errors": errors,
                     "seconds": round(time.monotonic() - t0, 1), **s})
    return rows


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def run_handwriting(llm: LLM) -> list[dict]:
    rows = []
    model = llm.cfg.vision_model or llm.cfg.model
    for png in sorted((ROOT / "amr" / "htr").glob("*.png")):
        truth = _squash((ROOT / "amr" / "truth" / f"{png.stem}.txt").read_text())
        t0 = time.monotonic()
        try:
            msg = llm.chat([{"role": "user", "content": [{"type": "text", "text": HANDWRITING}, image_part(png.read_bytes())]}],
                           model=model, temperature=0, max_tokens=1500)
            text, err = _squash(msg.get("content") or ""), None
        except LLMError as e:
            text, err = "", str(e)[:200]
        words = set(truth.split())
        rows.append({"id": png.stem, "seconds": round(time.monotonic() - t0, 1), "error": err,
                     "characters": len(truth), "edits": edit_distance(text, truth),
                     "words": len(words), "words_found": len(words & set(text.split()))})
    return rows


def run_healthbench(db, llm: LLM, use_tools: bool) -> list[dict]:
    rows = []
    person = Person(name="Sam", full_name="Sam Placeholder")  # nothing on file: these questions aren't about a record
    db.add(person)
    db.flush()
    try:
        for x in json.loads((ROOT / "hb" / "sample.json").read_text()):
            tools = Tools(db, person, sensitive=False)
            messages = [{"role": "system", "content": RULES + "\n\n" + _context(db, person)},
                        *[{"role": m["role"], "content": m["content"]} for m in x["prompt"]]]
            t0 = time.monotonic()
            try:
                text, _ = converse(llm, tools, messages, x["prompt"][-1]["content"], use_tools)
            except LLMError as e:
                text = f"(failed: {e})"[:300]
            rows.append({"id": x["id"], "theme": x["theme"], "seconds": round(time.monotonic() - t0, 1), "answer": text[:4000]})
    finally:
        db.rollback()
    return rows
