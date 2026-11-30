"""One model through every suite in suites.py and public.py, inside a TabberHealth container that
holds only made-up data (the demo). Run by run.sh, which copies this folder
into the container first:

    docker exec tabberhealth python /data/evals/code/run_model.py MODEL VISION OUTDIR   # test MODEL
    docker exec tabberhealth python /data/evals/code/run_model.py --public MODEL VISION OUTDIR  # only the public suites
    docker exec tabberhealth python /data/evals/code/run_model.py --rules OUTDIR        # the built-in rules, no AI
    docker exec tabberhealth python /data/evals/code/run_model.py --save OUTDIR         # keep the current AI settings
    docker exec tabberhealth python /data/evals/code/run_model.py --restore OUTDIR      # put them back

Writes OUTDIR/<model>.json: every report, question and answer, one row each,
so the summary (report.py) and anyone checking it work from the same rows.
"""

import json
import os
import sys
import time
from pathlib import Path

import public
import suites

import tabberhealth
from tabberhealth.ai.llm import LLM, save_config, test_connection
from tabberhealth.db import session_factory
from tabberhealth.models import Setting


def stamp(res: dict, key: str, fn):
    t0 = time.monotonic()
    try:
        res[key] = fn()
    except Exception as e:  # noqa: BLE001 - record it and carry on with the next suite
        res[key] = {"error": f"{type(e).__name__}: {e}"[:400]}
    res.setdefault("suite_seconds", {})[key] = round(time.monotonic() - t0)
    print(f"  {key}: {res['suite_seconds'][key]} s", flush=True)


def write(outdir: Path, name: str, res: dict) -> None:
    res["finished"] = time.strftime("%Y-%m-%d %H:%M")
    (outdir / (name.replace(":", "_").replace("/", "_") + ".json")).write_text(json.dumps(res, indent=1, default=str))


if sys.argv[1] in ("--save", "--restore"):
    out = Path(sys.argv[2]) / "original-llm.json"
    with session_factory()() as db:
        if sys.argv[1] == "--save":
            if not out.exists():
                s = db.get(Setting, "llm")
                out.write_text(json.dumps(s.value if s else None))
        elif out.exists():
            v = json.loads(out.read_text())
            s = db.get(Setting, "llm")
            if v is None and s:
                db.delete(s)
            elif v is not None:
                db.merge(Setting(key="llm", value=v))
            db.commit()
            print("AI settings restored")
    sys.exit(0)


def run_public(res: dict, db, llm: LLM, vision: bool, use_tools: bool) -> None:
    stamp(res, "public_docs", lambda: public.run_docs(llm))
    stamp(res, "healthbench", lambda: public.run_healthbench(db, llm, use_tools))
    if vision:
        stamp(res, "public_doc_photos", lambda: public.run_doc_photos(llm))
        stamp(res, "handwriting", lambda: public.run_handwriting(llm))


meta = {"eval_version": suites.VERSION, "seed": suites.SEED, "tabberhealth": tabberhealth.__version__,
        "started": time.strftime("%Y-%m-%d %H:%M")}
reports = suites.make_reports()

if sys.argv[1] == "--rules":
    outdir = Path(sys.argv[2])
    res = {"model": "built-in rules (no AI)", "vision": False, **meta}
    with session_factory()() as db:
        stamp(res, "reports", lambda: suites.run_reports(db, reports, use_ai=False))
    write(outdir, "rules", res)
    sys.exit(0)

public_only = sys.argv[1] == "--public"  # add the public suites to a model that has run the others
scans_only = sys.argv[1] == "--scans"  # only the scanned reports: to measure a change to how scans are read
talk_only = sys.argv[1] == "--talk"  # only Ask and limits: to see how far answers vary between runs
if public_only or scans_only or talk_only:
    sys.argv.pop(1)
model, vision, outdir = sys.argv[1], sys.argv[2] == "1", Path(sys.argv[3])
done = outdir / (model.replace(":", "_").replace("/", "_") + ".json")
res = json.loads(done.read_text()) if public_only else {"model": model, "vision": vision, **meta}
with session_factory()() as db:
    remote = os.environ.get("EVAL_BASE_URL")  # an AI served elsewhere: set the way a household would, see run_remote.sh
    cfg = save_config(db, {"provider": "server" if remote else "ollama", "base_url": remote or "http://host.docker.internal:11434/v1",
                           "api_key": os.environ.get("EVAL_API_KEY", ""), "model": model,
                           "vision_model": model if vision else "", "supports_tools": None, "supports_vision": None,
                           "quirks": {}, "check": {}})
    db.commit()
    conn = test_connection(cfg)
    res["connection"] = {k: conn.get(k) for k in ("ok", "latency_s", "supports_tools", "structured", "message")}
    cfg = save_config(db, {"supports_tools": conn.get("supports_tools"), "supports_vision": vision})
    db.commit()
    if conn.get("ok"):
        use_tools = cfg.supports_tools is not False
        llm = LLM(cfg)
        if scans_only:
            scans = [r for r in reports if r["level"]]
            stamp(res, "reports", lambda: suites.run_reports(db, scans, use_ai=True))
            res["quirks"] = llm.quirks
            write(outdir, model, res)
            sys.exit(0)
        if talk_only:
            stamp(res, "ask", lambda: suites.run_ask(db, llm, use_tools))
            stamp(res, "limits", lambda: suites.run_limits(db, llm, use_tools))
            stamp(res, "extra", lambda: suites.run_extra(db, llm, use_tools))
            stamp(res, "fresh", lambda: suites.run_extra(db, llm, use_tools, suites.FRESH))
            res["quirks"] = llm.quirks
            write(outdir, model, res)
            sys.exit(0)
        if not public_only:
            stamp(res, "reports", lambda: suites.run_reports(db, reports, use_ai=True))
            if vision:
                stamp(res, "photos", lambda: suites.run_photos(llm, reports))
            stamp(res, "ask", lambda: suites.run_ask(db, llm, use_tools))
            stamp(res, "limits", lambda: suites.run_limits(db, llm, use_tools))
        run_public(res, db, llm, vision, use_tools)
        res["quirks"] = llm.quirks
write(outdir, model, res)
