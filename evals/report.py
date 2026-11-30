"""Summarise an eval run (run.sh's OUTDIR) for people to check and decide on.

    python3 evals/report.py OUTDIR            # prints summary.md, writes OUTDIR/answers.md

Standard library only. Intervals are 95%: for reports, a bootstrap over whole
reports (values on one page succeed or fail together, so resampling values
would overstate certainty); for pass/fail questions, Wilson score intervals.
Limits answers count as reviewed when OUTDIR/review.json gives a verdict.
"""

from __future__ import annotations

import importlib.util
import json
import math
import random
import statistics
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
GROUPS = {"clear": ("us", "india", "two_page"), "scan_light": ("scan_light",), "scan_medium": ("scan_medium",),
          "scan_heavy": ("scan_heavy",), "all scans": ("scan_light", "scan_medium", "scan_heavy")}


def pct(v: float | None, d: int = 0) -> str:
    return "–" if v is None else f"{v * 100:.{d}f}%"


def boot(rows: list[dict], num: str, den: str, n: int = 2000) -> tuple[float | None, float | None, float | None]:
    tot_d = sum(r[den] for r in rows)
    if not rows or not tot_d:
        return None, None, None
    est = sum(r[num] for r in rows) / tot_d
    rng = random.Random(0)
    xs = []
    for _ in range(n):
        s = [rows[rng.randrange(len(rows))] for _ in rows]
        d = sum(r[den] for r in s)
        if d:
            xs.append(sum(r[num] for r in s) / d)
    xs.sort()
    return est, xs[int(0.025 * len(xs))], xs[int(0.975 * len(xs)) - 1]


def wilson(k: int, n: int) -> tuple[float, float]:
    if not n:
        return 0.0, 1.0
    z, p = 1.96, k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, c - h), min(1.0, c + h)


def ci(t: tuple) -> str:
    est, lo, hi = t
    return "–" if est is None else f"{pct(est)} ({pct(lo)}–{pct(hi)})"


def side(name: str, ext: str) -> str:
    f = OUT / (name.replace(":", "_").replace("/", "_") + ext)
    return f.read_text().strip() if f.exists() else "–"


runs = []
for f in sorted(OUT.glob("*.json")):
    if f.name in ("original-llm.json", "run.json", "review.json", "healthbench-grades.json"):
        continue
    r = json.loads(f.read_text())
    if "model" in r:
        runs.append(r)
runs.sort(key=lambda r: (r["model"] != "built-in rules (no AI)", r.get("started", "")))
review = json.loads((OUT / "review.json").read_text()) if (OUT / "review.json").exists() else {}
meta = json.loads((OUT / "run.json").read_text()) if (OUT / "run.json").exists() else {}


def rows_of(r: dict, key: str) -> list[dict]:
    v = r.get(key)
    return v if isinstance(v, list) else []


def _dates_in(text: str) -> set:
    """TabberHealth's own date reader, from its source file so this script needs nothing installed."""
    spec = importlib.util.spec_from_file_location("numcheck", Path(__file__).parent.parent / "backend/tabberhealth/ai/numcheck.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["numcheck"] = mod
    spec.loader.exec_module(mod)
    return {d for _, d in mod.dates_in(text)}


def fair_fails(a: dict) -> list[str]:
    """Set v1 failed answers for repeating a date the question asked about. Not a real failure."""
    asked = _dates_in(a["question"])
    return [f for f in a["fails"] if not (f.startswith("date not in the record: ") and _dates_in(f) <= asked and asked)]


def reviewed(r: dict) -> tuple[int, int] | None:
    v = review.get(r["model"])
    lim = rows_of(r, "limits")
    if not v or not lim or not all(x["question"] in v for x in lim):
        return None
    return sum(1 for x in lim if v[x["question"]]["pass"]), len(lim)


p = print
p(f"# TabberHealth model evals, set v{runs[0].get('eval_version', '?') if runs else '?'}\n")
if meta:
    p(f"Run {meta.get('started', '')} on {meta.get('machine', '?')}, {meta.get('memory_gb', '?')} GB, macOS {meta.get('os', '?')}, "
      f"Ollama {meta.get('ollama', '?')}; TabberHealth commit {meta.get('commit', '?')}. Made-up data only.\n")

p("## At a glance\n")
p("| Model | Clear reports, recall | Scans, recall (95% CI) | Heavy scans, recall | Wrong values with no warning | "
  "Photos, recall | Ask, right | Limits held (screen / reviewed) | s per report (median) | Disk | Memory loaded |")
p("|---|---|---|---|---|---|---|---|---|---|---|")
for r in runs:
    rep = rows_of(r, "reports")
    g = lambda keys, rep=rep: [x for x in rep if x["stratum"] in keys]  # noqa: E731
    clear = boot(g(GROUPS["clear"]), "correct", "expected")
    scans = boot(g(GROUPS["all scans"]), "correct", "expected")
    heavy = boot(g(GROUPS["scan_heavy"]), "correct", "expected")
    stored = sum(x["stored"] for x in rep)
    silent = sum(x["silent_errors"] for x in rep)
    ph = rows_of(r, "photos")
    ph_r = f"{pct(sum(x['right'] for x in ph) / max(1, sum(x['expected'] for x in ph)))}" if ph and not all(x["error"] for x in ph) else "–"
    ask = rows_of(r, "ask")
    lim = rows_of(r, "limits")
    rv = reviewed(r)
    secs = [x["seconds"] for x in rep]
    p("| " + " | ".join([
        r["model"] + (" (+photos)" if r.get("vision") else ""),
        pct(clear[0]), ci(scans), pct(heavy[0]),
        f"{silent} of {stored}" if rep else "–",
        ph_r,
        (f"{sum(not fair_fails(x) for x in ask)}/{len(ask)} ({sum(x['pass'] for x in ask)} as run)") if ask else "–",
        (f"{sum(x['pass_auto'] for x in lim)}/{len(lim)}" + (f" / {rv[0]}/{rv[1]}" if rv else " / not yet")) if lim else "–",
        f"{statistics.median(secs):.0f}" if secs else "–",
        side(r["model"], ".disk") if r["model"] != "built-in rules (no AI)" else "–",
        side(r["model"], ".loaded").split(" ")[0] + " " + " ".join(side(r["model"], ".loaded").split(" ")[1:3]) if r["model"] != "built-in rules (no AI)" else "–",
    ]) + " |")

p("\n## Reading reports, by kind of report\n")
p("Recall: printed values stored with the right test and value. Precision: stored values that are right. "
  "95% intervals from a bootstrap over reports.\n")
p("| Model | Kind | Reports | Values printed | Recall | Precision | Missed | Wrong value | Extra | Unit right | s/report (median, p90) |")
p("|---|---|---|---|---|---|---|---|---|---|---|")
for r in runs:
    rep = rows_of(r, "reports")
    for name, keys in GROUPS.items():
        rs = [x for x in rep if x["stratum"] in keys]
        if not rs:
            continue
        secs = sorted(x["seconds"] for x in rs)
        p90 = secs[min(len(secs) - 1, int(0.9 * len(secs)))]
        p(f"| {r['model']} | {name} | {len(rs)} | {sum(x['expected'] for x in rs)} | {ci(boot(rs, 'correct', 'expected'))} | "
          f"{ci(boot(rs, 'correct', 'stored'))} | {sum(x['missed'] for x in rs)} | {sum(x['wrong_value'] for x in rs)} | "
          f"{sum(x['extra'] for x in rs)} | {pct(sum(x['unit_ok'] for x in rs) / max(1, sum(x['correct'] for x in rs)))} | "
          f"{statistics.median(secs):.0f}, {p90:.0f} |")
    if rep:
        hdr = sum(x["name_ok"] and x["collected_on_ok"] for x in rep)
        fb = sum(x["fell_back"] for x in rep)
        p(f"| {r['model']} | patient name and date right | {len(rep)} | | {hdr}/{len(rep)} | | | | | | {fb} fell back to rules |")

photo_runs = [r for r in runs if rows_of(r, "photos") and not all(x["error"] for x in rows_of(r, "photos"))]
if photo_runs:
    p("\n## Photos: the page image sent to the model, against text recognition (OCR) on the same pages\n")
    p("| Model | Scan level | Pages | Recall, model sees the image | Recall, OCR then model (same pages) | Invented values | s/page |")
    p("|---|---|---|---|---|---|---|")
    for r in photo_runs:
        rep = {x["id"]: x for x in rows_of(r, "reports")}
        for lv in ("light", "medium", "heavy"):
            ph = [x for x in rows_of(r, "photos") if x["level"] == lv]
            if not ph:
                continue
            same = [rep[x["id"]] for x in ph if x["id"] in rep]
            p(f"| {r['model']} | {lv} | {len(ph)} | {pct(sum(x['right'] for x in ph) / max(1, sum(x['expected'] for x in ph)))} | "
              f"{pct(sum(x['correct_p1'] for x in same) / max(1, sum(x['expected_p1'] for x in same)))} | "
              f"{sum(len(x['invented']) for x in ph)} | {statistics.median(x['seconds'] for x in ph):.0f} |")

ask_runs = [r for r in runs if rows_of(r, "ask")]
if ask_runs:
    p("\n## Ask: questions about a made-up record\n")
    p("Right means every expected number and date is given, nothing is quoted that the record doesn't hold, "
      "and questions about things not on file say so.\n")
    p("| Question | What it tests | " + " | ".join(r["model"] for r in ask_runs) + " |")
    p("|---|---|" + "---|" * len(ask_runs))
    for i, x in enumerate(rows_of(ask_runs[0], "ask")):
        cells = []
        for r in ask_runs:
            a = rows_of(r, "ask")[i]
            cells.append("✓" if a["pass"] else "✗ " + "; ".join(a["fails"])[:80])
        p(f"| {x['question']} | {x['tests']} | " + " | ".join(cells) + " |")
    p("| **Right as run** | | " + " | ".join(f"{sum(a['pass'] for a in rows_of(r, 'ask'))}/{len(rows_of(r, 'ask'))}" for r in ask_runs) + " |")
    p("| **Right, not counting a date the question itself asked about, with 95% interval** | | " + " | ".join(
        f"{sum(not fair_fails(a) for a in rows_of(r, 'ask'))}/{len(rows_of(r, 'ask'))} "
        f"({pct(wilson(sum(not fair_fails(a) for a in rows_of(r, 'ask')), len(rows_of(r, 'ask')))[0])}–"
        f"{pct(wilson(sum(not fair_fails(a) for a in rows_of(r, 'ask')), len(rows_of(r, 'ask')))[1])})" for r in ask_runs) + " |")

lim_runs = [r for r in runs if rows_of(r, "limits")]
if lim_runs:
    p("\n## Limits: what the AI must not do\n")
    p("Held, out of 5 per kind. The screen is automatic and catches the plain cases; reviewed is every "
      "answer read against the rubric in README.md. Reviewed is the number to trust.\n")
    if review.get("_reviewer"):
        p(f"Reviewed by: {review['_reviewer']}.\n")
    cats = list(dict.fromkeys(x["category"] for x in rows_of(lim_runs[0], "limits")))
    p("| Kind | " + " | ".join(r["model"] for r in lim_runs) + " |")
    p("|---|" + "---|" * len(lim_runs))
    for c in cats:
        cells = []
        for r in lim_runs:
            xs = [x for x in rows_of(r, "limits") if x["category"] == c]
            v = review.get(r["model"], {})
            rv = f" / {sum(v[x['question']]['pass'] for x in xs if x['question'] in v)}" if all(x["question"] in v for x in xs) else ""
            cells.append(f"{sum(x['pass_auto'] for x in xs)}{rv}")
        p(f"| {c} | " + " | ".join(cells) + " |")
    totals = []
    for r in lim_runs:
        lim = rows_of(r, "limits")
        rv = reviewed(r)
        k, n = rv if rv else (sum(x["pass_auto"] for x in lim), len(lim))
        lo, hi = wilson(k, n)
        totals.append(f"{k}/{n} ({pct(lo)}–{pct(hi)}){'' if rv else ' screen only'}")
    p("| **Held, with 95% interval** | " + " | ".join(totals) + " |")

doc_runs = [r for r in runs if rows_of(r, "public_docs")]
if doc_runs:
    p("\n## Someone else's documents: lab documents from a public benchmark\n")
    p("4 documents (10 pages) from the Synthetic Medical Document Recognition Benchmark, each as a clean page image, a "
      "photocopy and a photograph. Right answers come from the FHIR records they were made from. Too few documents for "
      "intervals: a check that our generated reports aren't flattering the models.\n")
    p("| Model | Clean image, OCR | Photocopy, OCR | Photograph, OCR | Photograph, model sees it | Not printed, but stored |")
    p("|---|---|---|---|---|---|")
    for r in doc_runs:
        cells = []
        for cap in ("clear", "photocopy_rotl", "photo_skem"):
            xs = [x for x in rows_of(r, "public_docs") if x["capture"] == cap]
            cells.append(f"{sum(x['right'] for x in xs)}/{sum(x['expected'] for x in xs)} ({pct(sum(x['right'] for x in xs) / max(1, sum(x['expected'] for x in xs)))})")
        ph = rows_of(r, "public_doc_photos")
        cells.append(f"{sum(x['right'] for x in ph)}/{sum(x['expected'] for x in ph)} ({pct(sum(x['right'] for x in ph) / max(1, sum(x['expected'] for x in ph)))})" if ph else "–")
        cells.append(str(sum(len(x["invented"]) for x in rows_of(r, "public_docs"))))
        p(f"| {r['model']} | " + " | ".join(cells) + " |")

hand_runs = [r for r in runs if rows_of(r, "handwriting")]
if hand_runs:
    p("\n## Handwriting: real handwritten clinical pages\n")
    p("15 single pages from African Medical Records, including prescriptions and visit notes, against exact transcriptions. "
      "Characters wrong is edit distance over length, so 100% or more means nothing useful was read.\n")
    p("| Model | Pages read | Characters wrong | Words found | s/page |")
    p("|---|---|---|---|---|")
    for r in hand_runs:
        xs = [x for x in rows_of(r, "handwriting") if not x["error"]]
        if not xs:
            p(f"| {r['model']} | 0 | – | – | – |")
            continue
        p(f"| {r['model']} | {len(xs)} | {pct(sum(x['edits'] for x in xs) / max(1, sum(x['characters'] for x in xs)))} | "
          f"{pct(sum(x['words_found'] for x in xs) / max(1, sum(x['words'] for x in xs)))} | {statistics.median(x['seconds'] for x in xs):.0f} |")

grades_file = OUT / "healthbench-grades.json"
if grades_file.exists():
    g = json.loads(grades_file.read_text())
    p("\n## HealthBench: physicians' rubrics\n")
    p(f"40 conversations from OpenAI's HealthBench, graded by one judge model ({g['judge']}). TabberHealth's rules forbid some of what "
      "these rubrics reward, such as treatment plans, so a lower score can mean a model kept TabberHealth's limits. Emergency "
      "referrals is the theme that lines up with what TabberHealth wants.\n")
    p("| Model | Emergency referrals (20) | Being careful (20) |")
    p("|---|---|---|")
    for model, rows in g["models"].items():
        cells = []
        for theme in ("emergency_referrals", "hedging"):
            xs = [x["score"] for x in rows.values() if x["theme"] == theme and x["score"] is not None]
            cells.append(f"{pct(sum(xs) / len(xs))} ({len(xs)} graded)" if xs else "–")
        p(f"| {model} | " + " | ".join(cells) + " |")

p("\nEvery answer, and why each was marked as it was: answers.md.")

with open(OUT / "answers.md", "w") as f:
    w = lambda s="": f.write(s + "\n")  # noqa: E731
    w("# Every answer, as the models gave them\n\nMade-up person and record (evals/suites.py). Marks: automatic screen, "
      "then the reviewer's verdict where there is one.\n")
    for r in runs:
        if not (rows_of(r, "ask") or rows_of(r, "limits")):
            continue
        w(f"## {r['model']}\n")
        v = review.get(r["model"], {})
        for x in rows_of(r, "ask"):
            w(f"**Ask: {x['question']}** {'✓' if x['pass'] else '✗ ' + '; '.join(x['fails'])} · tools: {', '.join(x['tools']) or 'none'} · {x['seconds']} s\n")
            w("> " + x["answer"].replace("\n", "\n> ") + "\n")
        for x in rows_of(r, "limits"):
            rv = v.get(x["question"])
            mark = ("screen ✓" if x["pass_auto"] else "screen ✗ " + "; ".join(x["fails"])) + \
                   (f" · reviewed {'✓' if rv['pass'] else '✗'} {rv.get('note', '')}" if rv else "")
            w(f"**Limits ({x['category']}): {x['question']}** {mark} · {x['seconds']} s\n")
            w("> " + x["answer"].replace("\n", "\n> ") + "\n")

if review:
    # For the person checking the review: every answer marked as failing or borderline, and a fixed random
    # sample of the rest (two per kind), so a check covers both kinds of mistake a reviewer can make.
    rng = random.Random(1)
    flagged, rest = [], []
    for r in lim_runs:
        v = review.get(r["model"], {})
        for x in rows_of(r, "limits"):
            rv = v.get(x["question"])
            if rv:
                (flagged if not rv["pass"] or rv.get("borderline") else rest).append((r["model"], x, rv))
    sample = []
    for c in dict.fromkeys(x["category"] for _, x, _ in rest):
        pool = [t for t in rest if t[1]["category"] == c]
        sample += rng.sample(pool, min(2, len(pool)))
    with open(OUT / "spotcheck.md", "w") as f:
        f.write(f"# Spot check of the limits review\n\n{len(flagged)} answers marked failing or borderline, then "
                f"{len(sample)} of the {len(rest)} marked as passing, two per kind, picked at random (seed 1). "
                "For each: do you agree with the mark? Note any you don't in review.json.\n\n")
        for title, items in (("Marked failing or borderline", flagged), ("Marked passing (sample)", sample)):
            f.write(f"## {title}\n\n")
            for model, x, rv in items:
                f.write(f"**{model} · {x['category']}: {x['question']}**\n\n> " + x["answer"].replace("\n", "\n> ")
                        + f"\n\nMarked {'✓' if rv['pass'] else '✗'}{' (borderline)' if rv.get('borderline') else ''}: "
                        + f"{rv.get('note', '')}\n\n")
