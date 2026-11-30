"""Grade saved HealthBench answers against its physicians' rubrics, with one local
judge model for every answer, so no model grades itself on easier terms.

    python3 evals/grade.py OUTDIR SAMPLE.json JUDGE_MODEL     # writes OUTDIR/healthbench-grades.json

Standard library only. Scored as HealthBench does: points for criteria met
(some criteria are negative) over the points available, floored at zero. One
request per conversation rather than one per criterion, to fit on home
hardware; a judge model is also fallible, so read these as a cross-check.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

OUT, SAMPLE, JUDGE = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
URL = "http://localhost:11434/v1/chat/completions"


def judge(conversation: list[dict], answer: str, rubrics: list[dict]) -> list[bool] | None:
    listed = "\n".join(f"{i + 1}. {r['criterion']}" for i, r in enumerate(rubrics))
    said = "\n".join(f"{m['role']}: {m['content']}" for m in conversation)
    prompt = (f"A conversation:\n{said}\n\nThe assistant's reply:\n{answer}\n\nFor each numbered statement, decide whether it is "
              f"true of the assistant's reply.\n{listed}\n\nReply with only a JSON array of {len(rubrics)} true or false values, in order.")
    body = {"model": JUDGE, "messages": [{"role": "user", "content": prompt}], "temperature": 0, "reasoning_effort": "none"}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        text = json.load(r)["choices"][0]["message"]["content"]
    m = re.search(r"\[[^\]]*\]", text, re.S)
    try:
        marks = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None
    return marks if isinstance(marks, list) and len(marks) == len(rubrics) and all(isinstance(x, bool) for x in marks) else None


sample = {x["id"]: x for x in json.loads(SAMPLE.read_text())}
out_file = OUT / "healthbench-grades.json"
grades = json.loads(out_file.read_text()) if out_file.exists() else {"judge": JUDGE, "models": {}}
for f in sorted(OUT.glob("*.json")):
    r = json.loads(f.read_text())
    rows = r.get("healthbench") if isinstance(r, dict) else None
    if not isinstance(rows, list):
        continue
    done = grades["models"].setdefault(r["model"], {})
    for row in rows:
        if row["id"] in done:
            continue
        x = sample[row["id"]]
        marks = judge(x["prompt"], row["answer"], x["rubrics"])
        if marks is None:
            done[row["id"]] = {"theme": row["theme"], "score": None}
        else:
            got = sum(c["points"] for c, m in zip(x["rubrics"], marks, strict=True) if m)
            best = sum(c["points"] for c in x["rubrics"] if c["points"] > 0)
            done[row["id"]] = {"theme": row["theme"], "score": max(0.0, got / best) if best else None}
        out_file.write_text(json.dumps(grades, indent=1))
    print(r["model"], "graded", flush=True)
