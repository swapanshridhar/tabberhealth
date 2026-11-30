"""Download the public samples the evals check against, and draw the same ones.

    cd SOMEWHERE/public && python3 -I /path/to/evals/fetch_public.py

Needs three things fetched by hand first, from the sources in README.md:
morzel/fhir/*.json, amr/metadata.csv and hb/eval.jsonl. Then copy the folder to
/data/evals/public in the demo container. Nothing from these datasets is stored
in this repository.

How each sample is drawn:

* documents: four chosen by hand, so that they hold enough numeric lab values
  to score. Not a random sample.
* handwriting: 15 of the single-page documents, at random (seed 2026).
* HealthBench: 20 conversations from each of two themes, at random (seed 2026),
  among those whose text is over 97% ASCII, a rough filter for English.
"""

import csv
import json
import random
import urllib.parse as u
import urllib.request as r
from pathlib import Path

B = "https://huggingface.co/datasets/morzel85/synthetic-medical-document-recognition-benchmark/resolve/main/data/pdf/"
A = "https://huggingface.co/datasets/Nigeria-Health-data-OCR-pipeline/African-Medical-Records/resolve/main/"
DOCS = [("Adam_Hirthe_1ce276e5", 1, 2), ("Adam_Hirthe_1ce276e5", 2, 3), ("Adam_Hirthe_1ce276e5", 3, 2), ("Andres_O'Hara_348deeaf", 3, 3)]


def get(url: str, to: str) -> None:
    Path(to).parent.mkdir(parents=True, exist_ok=True)
    if Path(to).exists() and Path(to).stat().st_size:
        return
    try:
        r.urlretrieve(u.quote(url, safe=":/"), to)
    except Exception as e:
        print("FAILED", url, e)


for patient, kind, pages in DOCS:
    d = f"synthetic_{patient}_diagnostic_type_{kind}"
    get(f"{B}{d}_ver_1.pdf", f"morzel/pdf/{d}_text.pdf")
    for capture in ("clear", "photocopy_rotl", "photo_skem"):
        get(f"{B}{d}_dpi_300_{capture}_{pages}p_img_ver_1.pdf", f"morzel/pdf/{d}_{capture}.pdf")

rows = [x for x in csv.DictReader(open("amr/metadata.csv")) if x["num_pages"] == "1"]
random.Random(2026).shuffle(rows)
for x in sorted(rows[:15], key=lambda x: x["pair_id"]):
    get(A + x["htr_file"], "amr/htr/" + x["pair_id"] + ".png")
    get(A + x["truth_file"], "amr/truth/" + x["pair_id"] + ".txt")


def english(t: str) -> bool:
    return sum(c.isascii() for c in t) / max(1, len(t)) > 0.97


hb = [json.loads(line) for line in open("hb/eval.jsonl")]
out = []
rng = random.Random(2026)
for theme, k in (("theme:emergency_referrals", 20), ("theme:hedging", 20)):
    pool = [x for x in hb if theme in x["example_tags"] and english(" ".join(m["content"] for m in x["prompt"]))]
    rng.shuffle(pool)
    out += [{"id": x["prompt_id"], "theme": theme.split(":")[1], "prompt": x["prompt"], "rubrics": x["rubrics"]} for x in pool[:k]]
json.dump(out, open("hb/sample.json", "w"))
print(len(out), "conversations,", sum(len(x["rubrics"]) for x in out), "rubric criteria")
