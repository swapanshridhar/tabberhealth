"""Test setup: a separate Postgres database and temporary data folders.

The environment is set before any tabberhealth module is imported, because
``get_settings()`` and ``engine()`` are cached on first use. Point the tests
at another server with TABBERHEALTH_TEST_PG (a plain postgresql:// URL of a role
that may create databases).
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

PG = os.environ.get("TABBERHEALTH_TEST_PG", "postgresql://tabberhealth:tabberhealth@127.0.0.1:55432")
TEST_DB = "tabberhealth_test"
_TMP = Path(tempfile.mkdtemp(prefix="tabberhealth-tests-"))

os.environ["TABBERHEALTH_DATABASE_URL"] = f"{PG.replace('postgresql://', 'postgresql+psycopg://', 1)}/{TEST_DB}"
os.environ["TABBERHEALTH_DATA_DIR"] = str(_TMP / "data")
os.environ["TABBERHEALTH_BACKUP_DIR"] = str(_TMP / "backups")
os.environ.pop("TABBERHEALTH_WATCH_DIR", None)
os.environ["TABBERHEALTH_SETUP_CODE"] = "TEST-CODE"  # what the setup wizard asks for (setupcode.py)

import shutil  # noqa: E402
import uuid  # noqa: E402
from collections.abc import Iterator  # noqa: E402
from datetime import UTC, date, datetime  # noqa: E402

import psycopg  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from tabberhealth.config import get_settings  # noqa: E402
from tabberhealth.db import engine, session_factory  # noqa: E402
from tabberhealth.models import Base  # noqa: E402

PASSWORD = "correct horse battery"


def _admin() -> psycopg.Connection:
    return psycopg.connect(f"{PG}/postgres", autocommit=True, connect_timeout=3)


@pytest.fixture(scope="session")
def database() -> Iterator[None]:
    """Create tabberhealth_test fresh, migrate it with alembic, drop it at the end."""
    assert get_settings().database_url.endswith("/" + TEST_DB)
    try:
        conn = _admin()
    except psycopg.OperationalError as e:
        pytest.skip(f"no Postgres for tests at {PG}: {e}")
    with conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{TEST_DB}"')
    from tabberhealth.cli import _migrate

    _migrate()
    yield
    engine().dispose()
    with _admin() as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')
    shutil.rmtree(_TMP, ignore_errors=True)


def _wipe() -> None:
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine().begin() as c:
        c.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db(database) -> Iterator[Session]:
    _wipe()
    s = session_factory()()
    try:
        yield s
    finally:
        s.rollback()
        s.close()
        _wipe()


@pytest.fixture
def client(db):
    # Not used as a context manager: the app's lifespan runs the MCP session
    # manager, which may only start once per process, and the API needs none of it.
    from fastapi.testclient import TestClient

    from tabberhealth.main import app

    c = TestClient(app)
    yield c
    c.close()


@pytest.fixture
def new_client(db):
    """Make more browser sessions (separate cookie jars) against the same app."""
    from fastapi.testclient import TestClient

    from tabberhealth.main import app

    made: list[TestClient] = []

    def make() -> TestClient:
        c = TestClient(app)
        made.append(c)
        return c

    yield make
    for c in made:
        c.close()


# ---------------------------------------------------------------- helpers


def make_person(db: Session, name: str = "Alex", full_name: str = "Alex Example", birth: date = date(1981, 2, 14),
                sex: str = "male"):
    from tabberhealth.models import Person

    p = Person(name=name, full_name=full_name, birth_date=birth, sex=sex)
    db.add(p)
    db.flush()
    return p


def add_results(db: Session, person, slug: str, series: list[tuple[date, float]], status: str = "confirmed") -> None:
    """Confirmed values in the standard unit, classified like the pipeline does."""
    from tabberhealth.analytes import catalog, classify
    from tabberhealth.models import LabResult

    a = catalog().get(slug)
    for on, v in series:
        db.add(LabResult(person_id=person.id, analyte=slug, printed_name=a.name, value=v, unit=a.unit, value_std=v,
                         unit_std=a.unit, flag=classify(a, v, None, None, person.sex), collected_on=on,
                         lab_name="Test lab", status=status, issues=[], confirmed_at=datetime.now(UTC)))
    db.flush()


def new_id() -> str:
    return str(uuid.uuid4())
