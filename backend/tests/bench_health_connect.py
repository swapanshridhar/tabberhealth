"""How long a big Health Connect export takes, and the most memory it needs. Not a test: run it by hand.

    TABBERHEALTH_TEST_PG=postgresql://user:pass@127.0.0.1:5432 uv run --frozen python tests/bench_health_connect.py [--days 730] [--dir /tmp/x]

It makes two years of a busy watch (importfiles.big_export), zips it as Health Connect does, then in a fresh process each:
reads the database alone, and imports the ZIP through the real worker step into a throwaway database. Peak memory is the
process's own high-water mark, so it includes Python and the libraries.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

HERE = Path(__file__).parent


def peak_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(rss / (1 << 20) if sys.platform == "darwin" else rss / 1024, 1)  # bytes on macOS, KB on Linux


def child(stage: str, path: str, work: str) -> dict:
    os.environ.setdefault("TABBERHEALTH_DATA_DIR", str(Path(work) / "data"))
    if stage == "parse":
        from tabberhealth.ingest import health_connect

        start = time.monotonic()
        s = health_connect.parse_file(Path(path))
        return {"seconds": round(time.monotonic() - start, 1), "peak_mb": peak_mb(), "readings": len(s.vitals), "notes": s.notes}
    pg = os.environ["TABBERHEALTH_TEST_PG"]
    os.environ["TABBERHEALTH_DATABASE_URL"] = pg.replace("postgresql://", "postgresql+psycopg://", 1) + "/tabberhealth_bench"
    from tabberhealth.db import session_factory
    from tabberhealth.ingest.pipeline import process_document
    from tabberhealth.ingest.uploads import add_document
    from tabberhealth.models import Document, Person

    db = session_factory()()
    if stage == "add":
        p = Person(name="Bench", full_name="Bench Example")
        db.add(p)
        db.flush()
        doc = add_document(db, p.id, Path(path).read_bytes(), "Health Connect.zip")
        db.commit()
        return {"document": str(doc.id)}
    before = peak_mb()  # the worker's own code and libraries, before any file
    start = time.monotonic()
    process_document(db, uuid.UUID(path))
    doc = db.get(Document, uuid.UUID(path))
    return {"seconds": round(time.monotonic() - start, 1), "peak_mb": peak_mb(), "before_mb": before, "status": doc.status, "error": doc.error,
            "note": (doc.import_report or {}).get("lines")}


def run(stage: str, arg: str, work: str) -> dict:
    out = subprocess.run([sys.executable, __file__, "--child", stage, arg, work], capture_output=True, text=True, cwd=HERE.parent)
    if out.returncode:
        raise SystemExit(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=730)
    ap.add_argument("--hr-every", type=int, default=10, help="seconds between heart rate samples")
    ap.add_argument("--dir")
    ap.add_argument("--child", nargs=3)
    a = ap.parse_args()
    if a.child:
        print(json.dumps(child(*a.child)))
        return
    sys.path.insert(0, str(HERE))
    from importfiles import big_export

    work = Path(a.dir or tempfile.mkdtemp(prefix="hc-bench-"))
    db_path = work / "health_connect_export.db"
    if not db_path.exists():
        t = time.monotonic()
        big_export(db_path, days=a.days, hr_every_s=a.hr_every)
        print(f"made {db_path.stat().st_size / 1e6:.0f} MB of made-up data in {time.monotonic() - t:.0f} s")
    zip_path = work / "Health Connect.zip"
    if not zip_path.exists():
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(db_path, "health_connect_export.db")
    print(f"database {db_path.stat().st_size / 1e6:.0f} MB, ZIP {zip_path.stat().st_size / 1e6:.0f} MB")
    print("read the database:", run("parse", str(db_path), str(work)))
    if os.environ.get("TABBERHEALTH_TEST_PG"):
        import psycopg

        with psycopg.connect(os.environ["TABBERHEALTH_TEST_PG"] + "/postgres", autocommit=True) as c:
            c.execute('DROP DATABASE IF EXISTS "tabberhealth_bench" WITH (FORCE)')
            c.execute('CREATE DATABASE "tabberhealth_bench"')
        env = {**os.environ, "TABBERHEALTH_DATABASE_URL": os.environ["TABBERHEALTH_TEST_PG"].replace("postgresql://", "postgresql+psycopg://", 1) + "/tabberhealth_bench",
               "TABBERHEALTH_DATA_DIR": str(work / "data")}
        subprocess.run([sys.executable, "-c", "from tabberhealth.cli import _migrate; _migrate()"], check=True, env=env, cwd=HERE.parent)
        doc = run("add", str(zip_path), str(work))["document"]
        print("import the ZIP in the worker:", run("process", doc, str(work)))
        with psycopg.connect(os.environ["TABBERHEALTH_TEST_PG"] + "/postgres", autocommit=True) as c:
            c.execute('DROP DATABASE IF EXISTS "tabberhealth_bench" WITH (FORCE)')


if __name__ == "__main__":
    main()
