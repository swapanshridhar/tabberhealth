"""Updating safely.

A new version may change the database. Before it does, TabberHealth keeps a copy
of the database next to the live data (data_dir/pre-update, the last three
kept), and only then applies the changes. The changes run in one transaction,
so a failed update leaves the database as it was; the copy is there in case
anything else goes wrong. If the copy can't be made, TabberHealth refuses to
update and says why, rather than change a database it couldn't save.

`tabberhealth restore-db <file>` puts a copy back (with the previous version).
"""

from __future__ import annotations

import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from .config import get_settings

KEEP = 3


def config(url: str | None = None) -> Config:
    here = Path(__file__).resolve().parent.parent
    cfg = Config(str(here / "alembic.ini"))
    cfg.set_main_option("script_location", str(here / "migrations"))
    if url:
        cfg.attributes["url"] = url
    return cfg


def state(url: str | None = None) -> tuple[str | None, str, bool]:
    """(the database's version, the code's version, whether it holds anyone's data)."""
    cfg = config(url)
    head = ScriptDirectory.from_config(cfg).get_current_head()
    engine = create_engine(url or get_settings().db_url())
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
        try:
            has_data = bool(conn.execute(text("select exists (select 1 from account) or exists (select 1 from person)")).scalar())
        except Exception:  # noqa: BLE001 - a brand-new database has no tables yet
            has_data = False
    engine.dispose()
    return current, head, has_data


def snapshot(revision: str, folder: Path | None = None) -> Path:
    """A copy of the database as it is now, before changing it."""
    from .backup import _pg_env

    folder = folder or get_settings().data_dir / "pre-update"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    out = folder / f"tabberhealth-{revision}-{datetime.now(UTC):%Y%m%d-%H%M%S-%f}.dump"
    args, env = _pg_env()
    with open(out, "wb") as f:
        out.chmod(0o600)
        r = subprocess.run(["pg_dump", "--format=custom", "--no-owner", *args], stdout=f, stderr=subprocess.PIPE, env=env, timeout=1800)
    if r.returncode != 0:
        out.unlink(missing_ok=True)
        raise RuntimeError(r.stderr.decode()[:300] or "pg_dump failed")
    for old in sorted(folder.glob("tabberhealth-*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)[KEEP:]:
        old.unlink(missing_ok=True)
    return out


def migrate(url: str | None = None, keep_copy: bool = True) -> str:
    current, head, has_data = state(url)
    if current == head:
        return "The database is up to date."
    copy = None
    if keep_copy and current is not None and has_data:
        try:
            copy = snapshot(current)
        except Exception as e:  # noqa: BLE001
            sys.exit("TabberHealth didn't update the database: it couldn't save a copy of it first "
                     f"({str(e)[:200]}). Free some disk space in the data folder and start TabberHealth again. "
                     "Nothing was changed.")
    try:
        command.upgrade(config(url), "head")
    except Exception as e:
        where = f" A copy from just before is at {copy}." if copy else ""
        sys.exit(f"TabberHealth couldn't update the database ({type(e).__name__}: {str(e)[:200]}). The update was rolled back, "
                 f"so your data is as it was.{where} Go back to the previous version of TabberHealth and report this, "
                 "attaching Settings → Health → Download diagnostics.")
    return f"Updated the database from {current or 'new'} to {head}." + (f" A copy from before is kept at {copy}." if copy else "")


def restore_db(path: Path) -> None:
    """Put a pre-update copy back. Run it with the version that made the copy."""
    from .backup import _pg_env

    args, env = _pg_env()
    r = subprocess.run(["pg_restore", "--clean", "--if-exists", "--no-owner", *args, str(path)], capture_output=True, env=env,
                       timeout=1800)
    if r.returncode not in (0, 1):  # 1 = warnings only
        raise RuntimeError(r.stderr.decode()[:500])
