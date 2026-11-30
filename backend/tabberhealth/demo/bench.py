"""Extraction accuracy on generated, made-up lab reports.

``tabberhealth bench [--out results.json]`` generates reports in every layout,
reads each one through the real pipeline (with the configured AI if there is
one, otherwise with the built-in rules), and compares what was stored with
what was printed:

* precision: stored values that match a printed value / all stored values
* recall: printed values found with the right marker and standard value
* per-field accuracy: marker, value, unit and date of each found marker;
  patient name, birth date and collection date of each report

The bench adds temporary people and documents and removes them afterwards.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import random
import sys
import time
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.llm import load_config
from ..analytes import norm_unit
from ..ingest import storage
from ..ingest.pipeline import process_document
from ..ingest.rules import name_tokens
from ..models import Document, LabResult, Person
from .reports import LAYOUTS, random_date, random_patient, random_values
from .seed import rules_only

ORDER = ["us", "india", "two_page", "scanned"]


def _close(a: float | None, b: float) -> bool:
    return a is not None and abs(a - b) <= max(0.011, abs(b) * 0.01)


def _ratio(n: int, d: int) -> float | None:
    return round(n / d, 3) if d else None


def score(results: list[LabResult], expected: list[dict]) -> dict:
    """Match stored values to printed ones (one-to-one) and count fields."""
    stored = [r for r in results if r.value is not None or r.value_text]
    used: set[int] = set()
    tp = 0
    fields = defaultdict(lambda: [0, 0])  # name -> [right, total]
    for e in expected:
        same = [i for i, r in enumerate(stored) if i not in used and r.analyte == e["analyte"]]
        fields["marker"][1] += 1
        if not same:
            continue
        fields["marker"][0] += 1
        best = next((i for i in same if _close(stored[i].value_std, e["value"])), same[0])
        used.add(best)
        r = stored[best]
        ok_value = _close(r.value_std, e["value"]) and not e.get("unclear")
        tp += ok_value
        for name, ok in (("value", ok_value),
                         ("unit", norm_unit(r.unit) == norm_unit(e["unit"])),
                         ("date", r.collected_on == e["collected_on"])):
            fields[name][0] += bool(ok)
            fields[name][1] += 1
    return {"expected": len(expected), "stored": len(stored), "correct": tp, "fields": dict(fields)}


def run(db: Session, n: int = 12, seed: int = 7, mode: str | None = None, verbose: bool = True) -> dict:
    """Generate ``n`` reports round-robin over the layouts and score the pipeline on them."""
    cfg = load_config(db)
    use_ai = cfg.enabled if mode is None else mode == "ai"
    if use_ai and not cfg.enabled:
        raise RuntimeError("No AI is configured; run with mode='rules' or set one up in Settings.")
    rng = random.Random(seed)
    per: dict[str, dict] = {k: {"reports": 0, "expected": 0, "stored": 0, "correct": 0, "seconds": 0.0,
                                "fields": defaultdict(lambda: [0, 0]), "fallbacks": 0, "failed": 0} for k in ORDER}
    people: list[Person] = []
    shas: list[str] = []
    try:
        for i in range(n):
            layout = ORDER[i % len(ORDER)]
            patient = random_patient(rng)
            on = random_date(rng)
            values = random_values(rng)
            kw = {"seed": i} if layout == "scanned" else {}
            data, expected = LAYOUTS[layout](patient, on, values, **kw)
            person = Person(name=f"Bench {i + 1} (temporary)", full_name=patient.full_name,
                            birth_date=patient.birth_date, sex=patient.sex)
            db.add(person)
            db.flush()
            people.append(person)
            sha = storage.store(data)
            shas.append(sha)
            doc = Document(person_id=person.id, sha256=sha, filename=f"bench-{layout}-{i + 1}.pdf",
                           mime="application/pdf", size=len(data), source="bench", status="queued")
            db.add(doc)
            db.commit()
            t0 = time.monotonic()
            with contextlib.nullcontext() if use_ai else rules_only():
                process_document(db, doc.id)
            secs = time.monotonic() - t0
            db.refresh(doc)
            results = list(db.scalars(select(LabResult).where(LabResult.document_id == doc.id)))
            s = score(results, expected)
            p = per[layout]
            p["reports"] += 1
            p["seconds"] += secs
            p["failed"] += doc.status == "failed"
            p["fallbacks"] += bool(use_ai and doc.method == "rules")
            for k in ("expected", "stored", "correct"):
                p[k] += s[k]
            for name, (right, total) in s["fields"].items():
                p["fields"][name][0] += right
                p["fields"][name][1] += total
            prints_dob = layout in ("us", "two_page", "scanned")
            for name, ok, applies in (
                ("patient_name", bool(name_tokens(doc.printed_name) & name_tokens(patient.full_name)), True),
                ("birth_date", doc.printed_birth_date == patient.birth_date, prints_dob),
                ("collected_on", doc.collected_on == on, True),
            ):
                if applies:
                    p["fields"][name][0] += ok
                    p["fields"][name][1] += 1
            if verbose:
                print(f"  {i + 1:>3} {layout:<9} {s['correct']:>2}/{s['expected']:<2} found, {s['stored']:>2} stored, "
                      f"{secs:5.1f} s, method={doc.method}, status={doc.status}", file=sys.stderr)
    finally:
        db.rollback()
        for person in people:
            db.delete(db.get(Person, person.id))
        db.commit()
        storage.forget(db, shas)  # unless a report or a paper still uses the same file

    out = {"mode": "ai" if use_ai else "rules", "model": cfg.model if use_ai else None, "reports": n,
           "date": date.today().isoformat(), "layouts": {}}
    total = defaultdict(int)
    for layout, p in per.items():
        if not p["reports"]:
            continue
        out["layouts"][layout] = {
            "reports": p["reports"], "expected": p["expected"], "stored": p["stored"], "correct": p["correct"],
            "precision": _ratio(p["correct"], p["stored"]), "recall": _ratio(p["correct"], p["expected"]),
            "seconds_per_report": round(p["seconds"] / p["reports"], 2), "fell_back_to_rules": p["fallbacks"],
            "failed": p["failed"],
            "fields": {k: _ratio(r, t) for k, (r, t) in p["fields"].items()},
        }
        for k in ("expected", "stored", "correct"):
            total[k] += p[k]
    out["overall"] = {"precision": _ratio(total["correct"], total["stored"]),
                      "recall": _ratio(total["correct"], total["expected"]), **total}
    return out


def render(res: dict) -> str:
    fields = ["marker", "value", "unit", "date", "patient_name", "birth_date", "collected_on"]
    head = f"{'layout':<10}{'reports':>8}{'prec':>7}{'recall':>8}{'s/rep':>7}  " + "  ".join(f"{f[:10]:>10}" for f in fields)
    lines = [f"TabberHealth extraction bench · mode={res['mode']}" + (f" · model={res['model']}" if res["model"] else ""), head]

    def pct(v: float | None) -> str:
        return "   -" if v is None else f"{v * 100:5.1f}%"

    for layout, r in res["layouts"].items():
        lines.append(f"{layout:<10}{r['reports']:>8}{pct(r['precision']):>7}{pct(r['recall']):>8}{r['seconds_per_report']:>7}  "
                     + "  ".join(f"{pct(r['fields'].get(f)):>10}" for f in fields))
    o = res["overall"]
    lines.append(f"{'overall':<10}{res['reports']:>8}{pct(o['precision']):>7}{pct(o['recall']):>8}")
    return "\n".join(lines)


def main(out: str | None = None, n: int | None = None, mode: str | None = None, seed: int = 7) -> dict:
    from ..db import session_factory

    with session_factory()() as db:
        res = run(db, n=n or 12, seed=seed, mode=mode)
    print(render(res))
    if out:
        with open(out, "w") as f:
            json.dump(res, f, indent=2)
        print(f"wrote {out}")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m tabberhealth.demo.bench")
    ap.add_argument("--out")
    ap.add_argument("-n", type=int, default=12)
    ap.add_argument("--mode", choices=["ai", "rules"])
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    main(a.out, a.n, a.mode, a.seed)
