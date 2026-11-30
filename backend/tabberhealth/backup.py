"""Encrypted backups: one file per run with the database dump and every
stored document, encrypted with age (a passphrase or a public key) before it
touches the backup folder. Restore is the reverse: `tabberhealth restore`.

The archive is built on local disk under data_dir, never in the backup
folder (which may be a NAS) and never whole in memory. With an age key it is
encrypted as a stream. Passphrase encryption works in memory, so archives
too large for that ask for a key instead of risking the container."""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pyrage
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Setting
from .sealed import seal, unseal

PREFIX = "tabberhealth-"
SUFFIX = ".tar.age"
PASSPHRASE_MAX = 1_500_000_000  # bytes of archive a passphrase backup may hold in memory



def _archives(folder: Path) -> list[Path]:
    """Backups in a folder, newest first, under either name. The date comes after the name, so that's what's compared."""
    return sorted(folder.glob(PREFIX + "*" + SUFFIX), key=lambda p: p.name.removeprefix(PREFIX), reverse=True)


def backup_settings(db: Session) -> dict:
    s = db.get(Setting, "backup")
    v = s.value if s and isinstance(s.value, dict) else {}
    return {"configured": bool(v.get("passphrase") or v.get("recipient")), "mode": "key" if v.get("recipient") else "passphrase",
            "keep": v.get("keep", 14), "hour": v.get("hour", 3), "folder": str(get_settings().backup_dir)}


def save_backup_settings(db: Session, values: dict) -> dict:
    s = db.get(Setting, "backup")
    cur = dict(s.value) if s and isinstance(s.value, dict) else {}
    for k in ("passphrase", "recipient", "keep", "hour"):
        if values.get(k) is not None:
            cur[k] = seal(values[k]) if k == "passphrase" else values[k]
    if values.get("recipient"):
        cur.pop("passphrase", None)
    db.merge(Setting(key="backup", value=cur))
    db.commit()
    return backup_settings(db)


def _pg_env() -> tuple[list[str], dict]:
    url = make_url(get_settings().db_url().replace("+psycopg", ""))
    env = dict(os.environ)
    args = ["-d", url.database or "tabberhealth"]
    if url.username:
        args += ["-U", url.username]
    host = url.query.get("host") or url.host
    if host:
        args += ["-h", host if isinstance(host, str) else host[0]]
    if url.port:
        args += ["-p", str(url.port)]
    if url.password:
        env["PGPASSWORD"] = url.password
    return args, env


def run_backup(db: Session) -> dict:
    s = db.get(Setting, "backup")
    conf = s.value if s and isinstance(s.value, dict) else {}
    if not (conf.get("passphrase") or conf.get("recipient")):
        return {"ok": False, "message": "Set a backup passphrase or key first."}
    settings = get_settings()
    settings.backup_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="backup-", dir=settings.data_dir))  # local disk, next to the live data
    try:
        archive = work / "backup.tar"
        args, env = _pg_env()
        with open(work / "database.dump", "wb") as out:
            dump = subprocess.run(["pg_dump", "--format=custom", "--no-owner", *args], stdout=out,
                                  stderr=subprocess.PIPE, env=env, timeout=1800)
        if dump.returncode != 0:
            return {"ok": False, "message": "Database dump failed: " + dump.stderr.decode()[:300]}
        with tarfile.open(archive, mode="w") as tar:
            tar.add(work / "database.dump", arcname="database.dump")
            if settings.files_dir.exists():
                tar.add(settings.files_dir, arcname="files")
            for extra in ("secret.key",):
                p = settings.data_dir / extra
                if p.exists():
                    tar.add(p, arcname=extra)
        name = PREFIX + datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + SUFFIX
        tmp = settings.backup_dir / (name + ".partial")
        if conf.get("recipient"):
            pyrage.encrypt_file(str(archive), str(tmp), [pyrage.x25519.Recipient.from_str(conf["recipient"])])
        else:
            if archive.stat().st_size > PASSPHRASE_MAX:
                return {"ok": False, "message": "The backup is too large to encrypt with a passphrase. "
                                                "Switch to an age key in Settings → Backups."}
            tmp.write_bytes(pyrage.passphrase.encrypt(archive.read_bytes(), unseal(conf["passphrase"])))
        tmp.rename(settings.backup_dir / name)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    size = (settings.backup_dir / name).stat().st_size
    _prune(int(conf.get("keep", 14)))
    db.merge(Setting(key="backup_last", value={"name": name, "at": datetime.now(UTC).isoformat(), "size": size}))
    db.commit()
    return {"ok": True, "name": name, "size": size}


def _prune(keep: int) -> None:
    files = _archives(get_settings().backup_dir)
    for f in files[keep:]:
        f.unlink(missing_ok=True)


def list_backups() -> list[dict]:
    d = get_settings().backup_dir
    if not d.exists():
        return []
    return [{"name": f.name, "size": f.stat().st_size,
             "at": datetime.fromtimestamp(f.stat().st_mtime, UTC).isoformat()}
            for f in _archives(d)]


def restore(path: Path, passphrase: str | None = None, identity: str | None = None) -> None:
    """Restore into an empty install (called by the wizard before any account exists)."""
    settings = get_settings()
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "backup.tar"
        if identity:
            pyrage.decrypt_file(str(path), str(archive), [pyrage.x25519.Identity.from_str(identity)])
        else:
            archive.write_bytes(pyrage.passphrase.decrypt(path.read_bytes(), passphrase or ""))
        with tarfile.open(archive, mode="r") as tar:
            tar.extractall(tmp, filter="data")
        args, env = _pg_env()
        r = subprocess.run(["pg_restore", "--clean", "--if-exists", "--no-owner", *args, str(Path(tmp) / "database.dump")],
                           capture_output=True, env=env, timeout=1800)
        if r.returncode not in (0, 1):  # 1 = warnings only
            raise RuntimeError(r.stderr.decode()[:500])
        src = Path(tmp) / "files"
        if src.exists():
            shutil.copytree(src, settings.files_dir, dirs_exist_ok=True)
        key = Path(tmp) / "secret.key"
        if key.exists():
            settings.secret_file.write_text(key.read_text())
