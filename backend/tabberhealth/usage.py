"""How TabberHealth is being used, for Settings -> Health and the optional
Prometheus endpoint (/metrics). Counts and timings only: nothing about whose
records or what they say.
"""

from __future__ import annotations

import os
import statistics
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import __version__, problems
from .ai import privacy
from .ai.llm import load_config
from .backup import list_backups
from .config import get_settings
from .models import Account, ChatMessage, Document, LabResult, Person, Setting

AI_METHODS = ("text", "ocr", "vision")  # Document.method when the AI read it


def _median(xs: list[float]) -> float | None:
    return round(statistics.median(xs), 1) if xs else None


def _folder_bytes(path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                continue
    return total


HOW = {"text": "AI, from PDF text", "ocr": "AI, from scans", "vision": "AI, from images", "rules": "Built-in rules"}


def accuracy(db: Session, days: int = 90) -> dict:
    """How well reports were read, judged by the reviews: a value confirmed as
    read was right; one whose value, unit, test or date someone fixed was
    misread; one set aside as "not a value" shouldn't have been picked up.
    By how it was read. Imports from portals (structured) aren't read, so they
    don't count."""
    since = datetime.now(UTC) - timedelta(days=days)
    rows = db.execute(select(Document.method, LabResult.status, LabResult.corrected)
                      .join(Document, LabResult.document_id == Document.id)
                      .where(LabResult.created_at >= since, LabResult.status.in_(["confirmed", "auto", "rejected"]),
                             Document.method.in_(list(HOW)))).all()
    groups: dict[str, dict] = {}
    for method, status, corrected in rows:
        for key in (method, "all"):
            g = groups.setdefault(key, {"reviewed": 0, "right": 0, "corrected": 0, "not_a_value": 0})
            g["reviewed"] += 1
            if status == "rejected":
                g["not_a_value"] += 1
            elif corrected:
                g["corrected"] += 1
            else:
                g["right"] += 1
    out = [{"how": HOW.get(k, k), **v, "right_pct": round(100 * v["right"] / v["reviewed"]) if v["reviewed"] >= 10 else None}
           for k, v in groups.items() if k != "all"]
    total = groups.get("all")
    return {"days": days, "by_how": sorted(out, key=lambda g: -g["reviewed"]),
            "all": {**total, "right_pct": round(100 * total["right"] / total["reviewed"]) if total["reviewed"] >= 10 else None}
            if total else None}


def usage(db: Session, days: int = 30) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    docs = db.execute(select(Document.method, Document.status, Document.read_seconds)
                      .where(Document.created_at >= since, Document.status != "duplicate")).all()
    ai = [d for d in docs if d.method in AI_METHODS]
    rules = [d for d in docs if d.method == "rules"]
    values = dict(db.execute(select(LabResult.status, func.count()).where(LabResult.created_at >= since)
                             .group_by(LabResult.status)).all())
    answers = db.scalars(select(ChatMessage.meta).where(ChatMessage.role == "assistant", ChatMessage.created_at >= since)).all()
    s = get_settings()
    try:
        db_bytes = db.execute(text("select pg_database_size(current_database())")).scalar()
    except Exception:  # noqa: BLE001 - another database may not allow it
        db_bytes = None
    backups = list_backups()
    last = db.get(Setting, "backup_last")
    return {
        "days": days,
        "reports": {
            "total": len(docs), "by_ai": len(ai), "by_rules": len(rules),
            "imported": len([d for d in docs if d.method == "structured"]),
            "failed": len([d for d in docs if d.status == "failed"]),
            "seconds_ai": _median([d.read_seconds for d in ai if d.read_seconds is not None]),
            "seconds_rules": _median([d.read_seconds for d in rules if d.read_seconds is not None]),
        },
        "values": {
            "confirmed": values.get("confirmed", 0), "auto": values.get("auto", 0), "rejected": values.get("rejected", 0),
            "waiting": db.scalar(select(func.count()).select_from(LabResult).where(LabResult.status == "pending")),
        },
        "questions": {
            "total": len(answers),
            "outside": len([m for m in answers if (m or {}).get("sent_to")]),
            "seconds": _median([float(m["seconds"]) for m in answers if m and m.get("seconds") is not None]),
        },
        "storage": {"documents_bytes": _folder_bytes(s.files_dir) if s.files_dir.exists() else 0, "database_bytes": db_bytes},
        "backups": {"count": len(backups), "bytes": sum(b["size"] for b in backups),
                    "last_at": (last.value or {}).get("at") if last else None},
        "people": db.scalar(select(func.count(Person.id))),
        "accounts": db.scalar(select(func.count(Account.id))),
        "accuracy": accuracy(db),
    }


def prometheus(db: Session) -> str:
    """The same numbers, all-time counters and current gauges, in Prometheus's text format."""
    lines: list[str] = []

    def metric(name: str, kind: str, help_: str, samples: list[tuple[dict, float | int | None]]) -> None:
        lines.append(f"# HELP tabberhealth_{name} {help_}")
        lines.append(f"# TYPE tabberhealth_{name} {kind}")
        for labels, v in samples:
            if v is None:
                continue
            lab = "{" + ",".join(f'{k}="{val}"' for k, val in labels.items()) + "}" if labels else ""
            lines.append(f"tabberhealth_{name}{lab} {v}")

    u = usage(db)
    cfg = load_config(db)
    metric("info", "gauge", "TabberHealth's version.", [({"version": __version__}, 1)])
    metric("people", "gauge", "People with a record.", [({}, u["people"])])
    metric("accounts", "gauge", "Accounts that can sign in.", [({}, u["accounts"])])
    docs = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    metric("documents", "gauge", "Documents by status.", [({"status": k}, v) for k, v in sorted(docs.items())])
    methods = dict(db.execute(select(Document.method, func.count()).where(Document.method.is_not(None))
                              .group_by(Document.method)).all())
    metric("documents_read_total", "counter", "Documents read, by how.",
           [({"how": "ai" if k in AI_METHODS else k}, v) for k, v in sorted(methods.items())])
    vals = dict(db.execute(select(LabResult.status, func.count()).group_by(LabResult.status)).all())
    metric("values", "gauge", "Lab values by status.", [({"status": k}, v) for k, v in sorted(vals.items())])
    metric("questions_last_30_days", "gauge", "Questions answered in the last 30 days.",
           [({"where": "outside"}, u["questions"]["outside"]),
            ({"where": "home"}, u["questions"]["total"] - u["questions"]["outside"])])
    metric("report_read_seconds", "gauge", "Median seconds to read a report in the last 30 days.",
           [({"how": "ai"}, u["reports"]["seconds_ai"]), ({"how": "rules"}, u["reports"]["seconds_rules"])])
    metric("answer_seconds", "gauge", "Median seconds to answer a question in the last 30 days.", [({}, u["questions"]["seconds"])])
    acc = u["accuracy"]
    metric("reading_right_ratio", "gauge", "Share of reviewed values read right, last 90 days, by how they were read.",
           [({"how": g["how"]}, round(g["right"] / g["reviewed"], 3)) for g in acc["by_how"] if g["reviewed"]])
    metric("ai_configured", "gauge", "1 if an AI is connected.", [({}, int(cfg.enabled))])
    metric("ai_outside", "gauge", "1 if the AI is outside the network.", [({}, int(privacy.outside(cfg)))])
    open_by_kind = {k: 0 for k in problems.KINDS}
    from .models import Problem

    for kind, n in db.execute(select(Problem.kind, func.count()).where(Problem.resolved_at.is_(None)).group_by(Problem.kind)):
        open_by_kind[kind] = n
    metric("problems_open", "gauge", "Open problems, by kind (Settings -> Health).",
           [({"kind": k}, v) for k, v in sorted(open_by_kind.items())])
    metric("problems_open_total", "gauge", "All open problems.", [({}, sum(open_by_kind.values()))])
    last = u["backups"]["last_at"]
    metric("last_backup_timestamp_seconds", "gauge", "When the last backup finished.",
           [({}, int(datetime.fromisoformat(last).timestamp()) if last else None)])
    metric("backups_bytes", "gauge", "Size of the kept backups.", [({}, u["backups"]["bytes"])])
    metric("documents_bytes", "gauge", "Size of the stored documents.", [({}, u["storage"]["documents_bytes"])])
    metric("database_bytes", "gauge", "Size of the database.", [({}, u["storage"]["database_bytes"])])
    s = get_settings()
    if s.data_dir.exists():
        import shutil

        metric("disk_free_bytes", "gauge", "Free space on the data disk.", [({}, shutil.disk_usage(s.data_dir).free)])
    return "\n".join(lines) + "\n"
