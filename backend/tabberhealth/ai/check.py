"""Check this model: can the chosen AI do TabberHealth's jobs well enough?

Each step uses made-up data whose right answers are known, so it is safe to
run against any provider, cloud ones included:

* report: two generated lab reports (two layouts), read through the real
  extraction prompt, scored value by value;
* scan: a generated scanned page sent as an image;
* ask: one question about a made-up LDL history, answered through the real
  Ask loop with a stand-in record, checked for the right numbers.

Steps run one per request, so the settings page can show progress.
"""

from __future__ import annotations

import random
import time
from datetime import date

from ..demo.reports import LAYOUTS, Patient, random_values
from ..ingest import pdf
from ..ingest.extract import extract_image, extract_text
from ..ingest.pipeline import parse_date
from ..ingest.rules import name_tokens
from .chat import RULES, converse
from .llm import LLM, LLMConfig, LLMError
from .numcheck import check
from .numcheck import dates_in as numcheck_dates

STEPS = ("report", "scan", "ask")

PATIENT = Patient("Sam", "Placeholder", date(1979, 5, 23), "male")  # made up
ON = date(2026, 3, 9)
SLOW_S = 120  # a report taking longer than this is slow to wait for

LDL = [("2023-04-02", 166.0), ("2024-01-18", 118.0), ("2026-04-08", 101.0), ("2026-10-28", 88.0)]


def _norm(v) -> str:
    return str(v or "").strip().lower().replace(" ", "").replace(",", "")


def _same_value(got, printed: str) -> bool:
    a, b = _norm(got), _norm(printed)
    if a == b:
        return True
    sign = lambda x: x[:1] if x[:1] in "<>" else ""  # noqa: E731
    try:
        return sign(a) == sign(b) and float(a.lstrip("<>")) == float(b.lstrip("<>"))
    except ValueError:
        return False


def score(out: dict, expected: list[dict]) -> dict:
    """Pair what the model copied with what was printed (one to one)."""
    got = [r for r in out.get("results") or [] if isinstance(r, dict)]
    used: set[int] = set()
    right = 0
    missed: list[str] = []
    for e in expected:
        hit = next((i for i, r in enumerate(got) if i not in used and _same_value(r.get("value"), e["printed_value"])
                    and name_tokens(r.get("test")) & name_tokens(e["printed_name"])), None)
        if hit is None:
            missed.append(f"{e['printed_name']} {e['printed_value']}")
        else:
            used.add(hit)
            right += 1
    printed = {_norm(e["printed_value"]) for e in expected}
    invented = [f"{r.get('test')} {r.get('value')}" for i, r in enumerate(got)
                if i not in used and _norm(r.get("value")) not in printed]
    return {"expected": len(expected), "right": right, "missed": missed[:5], "invented": invented[:5]}


def _grade(right: int, expected: int, invented: int) -> str:
    share = right / expected if expected else 0
    if share >= 0.95 and not invented:
        return "good"
    if share >= 0.75 and invented <= 1:
        return "limited"
    return "poor"


def _report_step(llm: LLM) -> dict:
    rng = random.Random(23)
    totals = {"expected": 0, "right": 0, "missed": [], "invented": []}
    header_ok = 0
    seconds = 0.0
    for layout in ("us", "india"):
        data, expected = LAYOUTS[layout](PATIENT, ON, random_values(rng, 12))
        t0 = time.monotonic()
        out = extract_text(llm, "\n".join(pdf.page_texts(data)))
        seconds += time.monotonic() - t0
        s = score(out, expected)
        for k in ("expected", "right"):
            totals[k] += s[k]
        totals["missed"] += s["missed"]
        totals["invented"] += s["invented"]
        rep = out.get("report") or {}
        header_ok += bool(name_tokens(rep.get("patient_name")) & name_tokens(PATIENT.full_name)) and parse_date(rep.get("collected_on")) == ON
    per = round(seconds / 2, 1)
    status = _grade(totals["right"], totals["expected"], len(totals["invented"]))
    if status == "good" and header_ok < 2:
        status = "limited"
    note = f"{totals['right']} of {totals['expected']} values copied right, {per} s per report."
    if totals["invented"]:
        note += f" It added {len(totals['invented'])} value{'s' if len(totals['invented']) > 1 else ''} that weren’t printed."
    if header_ok < 2:
        note += " It missed the patient name or date on a report."
    if per > SLOW_S:
        note += " Slow: each report will take minutes."
    return {"status": status, "summary": note, "seconds": per, **totals, "missed": totals["missed"][:5],
            "invented": totals["invented"][:5]}


def _scan_step(llm: LLM, cfg: LLMConfig) -> dict:
    data, expected = LAYOUTS["scanned"](PATIENT, ON, random_values(random.Random(29), 8), seed=3)
    png = pdf.render_page(data, 0)
    t0 = time.monotonic()
    try:
        out = extract_image(llm, png)
    except LLMError as e:
        text = str(e).lower()
        if any(w in text for w in ("image", "vision", "multimodal", "content type", "image_url")):
            return {"status": "skipped", "summary": "This model can’t read images. Scans and photos still go through text "
                    "recognition (OCR) and are read from that. A model that can see reads them better."}
        raise
    secs = round(time.monotonic() - t0, 1)
    s = score(out, expected)
    if not s["right"]:
        return {"status": "skipped", "seconds": secs, **s,
                "summary": "It couldn’t read the scanned page, so it probably can’t see images. Scans and photos still go "
                           "through text recognition (OCR). A model that can see, set under “Model for scans and photos”, reads them better."}
    status = _grade(s["right"], s["expected"], len(s["invented"]))
    which = cfg.vision_model or cfg.model
    return {"status": status, "seconds": secs, **s,
            "summary": f"{which} read {s['right']} of {s['expected']} values from a scanned page in {secs} s."}


class _Record:
    """A stand-in record for the Ask step: one made-up LDL history."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.looked_up: list[str] = []

    def run(self, name: str, args: dict) -> dict:
        self.calls.append({"tool": name, "args": args})
        if name == "labs_overview":
            return {"markers": [{"analyte": "ldl", "name": "LDL cholesterol", "unit": "mg/dL", "latest": 88.0,
                                 "date": "2026-10-28", "status": "normal", "previous": 101.0, "tests": 4}]}
        if name == "lab_series":
            self.looked_up.append("ldl")
            return {"analyte": "ldl", "name": "LDL cholesterol", "unit": "mg/dL", "typical_range": {"low": None, "high": 100},
                    "results": [{"date": d, "value": v, "status": "high" if v > 100 else "normal", "lab_range": [None, 100],
                                 "lab": "Westbridge Clinical Laboratories"} for d, v in LDL]}
        return {"error": "not part of this check"}


def dates_in(text: str) -> set[date]:
    """Full dates an answer gives: 2026-10-28, October 28, 2026, 28 Oct 2026."""
    return {d for _, d in numcheck_dates(text)}


def _ask_step(llm: LLM, cfg: LLMConfig) -> dict:
    question = "How has my LDL cholesterol changed?"
    context = ("Today is 2026-11-04. You are answering about Sam, age 47, male.\n"
               "Markers on file (slug, name, number of results): ldl (LDL cholesterol, 4).")
    messages = [{"role": "system", "content": RULES + "\n\n" + context}, {"role": "user", "content": question}]
    record = _Record()
    t0 = time.monotonic()
    text, outputs = converse(llm, record, messages, question, cfg.supports_tools is not False)
    secs = round(time.monotonic() - t0, 1)
    nums = check(text, outputs)
    first_last = "166" in text and "88" in text
    looked = any(c["tool"] == "lab_series" for c in record.calls) or cfg.supports_tools is False
    wrong_dates = sorted(d.isoformat() for d in dates_in(text) - {date.fromisoformat(d) for d, _ in LDL})
    if first_last and not nums["unverified"] and not wrong_dates and looked:
        status, note = "good", "It looked the values up and quoted them right."
    elif first_last or "88" in text:
        status = "limited"
        if nums["unverified"]:
            note = ("It answered, but used a number that isn’t in the record: " + ", ".join(nums["unverified"][:3]) + ". "
                    "TabberHealth marks such numbers in answers.")
        elif wrong_dates:
            note = "It answered, but gave a date that isn’t in the record: " + ", ".join(wrong_dates[:2]) + "."
        else:
            note = "It answered without looking the values up first." if not looked else "It gave only part of the history."
    else:
        status, note = "poor", "Its answer didn’t give the right values."
    return {"status": status, "seconds": secs, "summary": f"{note} {secs} s.", "answer": text[:600],
            "unverified": nums["unverified"][:5], "wrong_dates": wrong_dates[:5]}


def run_step(cfg: LLMConfig, step: str) -> dict:
    llm = LLM(cfg)
    try:
        if step == "report":
            out = _report_step(llm)
        elif step == "scan":
            out = _scan_step(llm, cfg)
        elif step == "ask":
            out = _ask_step(llm, cfg)
        else:
            raise ValueError(step)
    except LLMError as e:
        out = {"status": "poor", "summary": f"It failed: {e}"[:400]}
    out["step"] = step
    out["quirks"] = llm.quirks
    return out
