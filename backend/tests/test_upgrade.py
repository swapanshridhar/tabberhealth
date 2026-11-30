"""Updating safely: a copy before the database changes, a clear stop when it
can't be made or the change fails, and every 0.1.0 database upgrades."""

from __future__ import annotations

import shutil
import uuid

import pytest
from alembic import command
from conftest import PG, _admin
from sqlalchemy import create_engine, text

from tabberhealth import upgrade

V010 = "e7d2b6a19c34"  # the database version TabberHealth 0.1.0 shipped with


@pytest.fixture
def other_db():
    name = f"tabberhealth_up_{uuid.uuid4().hex[:8]}"
    with _admin() as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    yield f"{PG.replace('postgresql://', 'postgresql+psycopg://', 1)}/{name}"
    with _admin() as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def test_a_010_database_upgrades_with_its_data(other_db):
    assert upgrade.migrate(other_db, keep_copy=False).startswith("Updated the database from new")
    e = create_engine(other_db)
    with e.begin() as c:
        c.execute(text("insert into person (id, name, full_name, other_names, is_demo, color, created_at) "
                       "values (gen_random_uuid(), 'Alex', 'Alex Example', '[]', false, '#4F46E5', now())"))
    command.downgrade(upgrade.config(other_db), V010)
    current, head, has_data = upgrade.state(other_db)
    assert current == V010 and head != V010 and has_data
    assert "from " + V010 in upgrade.migrate(other_db, keep_copy=False)
    with e.connect() as c:
        assert c.execute(text("select full_name from person")).scalar() == "Alex Example"
    e.dispose()
    assert upgrade.migrate(other_db) == "The database is up to date."


def test_it_refuses_to_update_without_a_copy(other_db, monkeypatch):
    upgrade.migrate(other_db, keep_copy=False)
    e = create_engine(other_db)
    with e.begin() as c:
        c.execute(text("insert into person (id, name, full_name, other_names, is_demo, color, created_at) "
                       "values (gen_random_uuid(), 'Alex', 'Alex Example', '[]', false, '#4F46E5', now())"))
    e.dispose()
    command.downgrade(upgrade.config(other_db), V010)
    monkeypatch.setattr(upgrade, "snapshot", lambda rev: (_ for _ in ()).throw(OSError("No space left on device")))
    with pytest.raises(SystemExit, match="didn't update the database"):
        upgrade.migrate(other_db)
    assert upgrade.state(other_db)[0] == V010  # nothing changed


def test_a_failed_update_says_what_to_do(other_db, monkeypatch, tmp_path):
    upgrade.migrate(other_db, keep_copy=False)
    command.downgrade(upgrade.config(other_db), V010)
    monkeypatch.setattr(upgrade.command, "upgrade", lambda cfg, rev: (_ for _ in ()).throw(RuntimeError("column exists")))
    with pytest.raises(SystemExit, match="rolled back"):
        upgrade.migrate(other_db, keep_copy=False)


@pytest.mark.skipif(not shutil.which("pg_dump"), reason="needs pg_dump")
def test_the_copy_is_made_and_pruned(db, tmp_path):
    try:
        copies = [upgrade.snapshot("rev", tmp_path) for _ in range(4)]
    except RuntimeError as e:  # e.g. pg_dump older than the server
        pytest.skip(str(e))
    assert all(c.suffix == ".dump" for c in copies)
    assert len(list(tmp_path.glob("*.dump"))) == upgrade.KEEP and (copies[-1].stat().st_mode & 0o777) == 0o600
