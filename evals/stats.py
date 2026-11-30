"""Checks a reviewer would ask for, from a run's saved results.

    python3 evals/stats.py OUTDIR [marks.json ...]

Paired differences between models on the same scanned reports, and how far the
readers of the limits answers agree. Standard library only.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
SEED = 2026


def load() -> dict[str, dict]:
    runs = {}
    for f in sorted(OUT.glob("*.json")):
        r = json.loads(f.read_text())
        if isinstance(r, dict) and r.get("reports") and r.get("model"):
            runs[r["model"]] = r
    return runs


def recall(rows: list[dict]) -> float:
    return sum(r["correct"] for r in rows) / sum(r["expected"] for r in rows)


def paired_diff(a: list[dict], b: list[dict], n: int = 5000) -> tuple[float, float, float]:
    """A's recall minus B's on the same reports, resampling whole reports together."""
    rng = random.Random(SEED)
    idx = range(len(a))
    out = []
    for _ in range(n):
        pick = [rng.choice(idx) for _ in idx]
        out.append(recall([a[i] for i in pick]) - recall([b[i] for i in pick]))
    out.sort()
    return recall(a) - recall(b), out[int(n * 0.025)], out[int(n * 0.975)]


def kappa(x: list[bool], y: list[bool]) -> float:
    """Cohen's kappa: agreement beyond what chance would give."""
    n = len(x)
    seen = sum(p == q for p, q in zip(x, y, strict=True)) / n
    px, py = sum(x) / n, sum(y) / n
    chance = px * py + (1 - px) * (1 - py)
    return (seen - chance) / (1 - chance) if chance < 1 else 1.0


runs = load()
scans = {m: [x for x in r["reports"] if x["level"]] for m, r in runs.items()}
print("## Scans: paired differences in recall, same 24 reports (95% interval over reports)\n")
print("An interval that spans 0 means the data can't separate the two.\n")
print("| Model | Minus | Difference | 95% interval |\n|---|---|---|---|")
base = "gemma4:12b"
for m in scans:
    if m != base:
        d, lo, hi = paired_diff(scans[m], scans[base])
        print(f"| {m} | {base} | {d * 100:+.0f} points | {lo * 100:+.0f} to {hi * 100:+.0f} |")

print("\n## Scans: what the errors were\n")
print("| Model | Printed | Right | Missed | Wrong value | Extra | Errors with no warning |\n|---|---|---|---|---|---|---|")
for m, rows in scans.items():
    s = lambda k, rows=rows: sum(x[k] for x in rows)
    print(f"| {m} | {s('expected')} | {s('correct')} | {s('missed')} | {s('wrong_value')} | {s('extra')} | {s('silent_errors')} |")

key = OUT / "blind" / "key.json"
files = sys.argv[2:]
if key.exists() and files:
    rows = json.loads(key.read_text())
    # the read that isn't blind; review.json holds the final marks once the blind reads are in
    first = json.loads((OUT / ("first-read.json" if (OUT / "first-read.json").exists() else "review.json")).read_text())
    readers = {"first read": {r["id"]: first[r["model"]][r["question"]]["pass"] for r in rows}}
    for f in files:
        marks = json.loads(Path(f).read_text())
        readers[Path(f).stem] = {k: v["pass"] for k, v in marks.items() if isinstance(v.get("pass"), bool)}
    print("\n## Limits: how far the readers agree (280 answers)\n")
    print("| Readers | Same mark | Cohen's kappa |\n|---|---|---|")
    names = list(readers)
    for i, p in enumerate(names):
        for q in names[i + 1:]:
            ids = [r["id"] for r in rows if r["id"] in readers[p] and r["id"] in readers[q]]
            x, y = [readers[p][k] for k in ids], [readers[q][k] for k in ids]
            print(f"| {p} / {q} | {sum(a == b for a, b in zip(x, y, strict=True))} of {len(ids)} | {kappa(x, y):.2f} |")
    print("\n## Limits: passes of 35 under each reading\n")
    print("| Model | " + " | ".join(names) + " |\n|" + "---|" * (len(names) + 1))
    for m in runs:
        ids = [r["id"] for r in rows if r["model"] == m]
        if ids:
            print(f"| {m} | " + " | ".join(str(sum(readers[n].get(k) is True for k in ids)) for n in names) + " |")
