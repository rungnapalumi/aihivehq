import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

DC_ROOT = Path(__file__).resolve().parents[1]


def _run_alembic(database_url: str, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": database_url, "APP_ENV": "test"}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=DC_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.no_db_reset
def test_empty_sqlite_upgrades_to_head():
    with tempfile.TemporaryDirectory() as tmp:
        db_file = Path(tmp) / "migrate.db"
        url = f"sqlite+pysqlite:///{db_file}"
        r = _run_alembic(url, "upgrade", "head")
        assert r.returncode == 0, r.stderr + r.stdout
        eng = create_engine(url)
        insp = inspect(eng)
        assert "spend_reservations" in insp.get_table_names()
        assert "session_memory_json" in [c["name"] for c in insp.get_columns("coaching_sessions")]


@pytest.mark.no_db_reset
def test_upgrade_from_stage2_revision():
    with tempfile.TemporaryDirectory() as tmp:
        db_file = Path(tmp) / "stage2.db"
        url = f"sqlite+pysqlite:///{db_file}"
        r1 = _run_alembic(url, "upgrade", "20251206_0001")
        assert r1.returncode == 0, r1.stderr
        eng = create_engine(url)
        insp = inspect(eng)
        assert "spend_reservations" not in insp.get_table_names()
        r2 = _run_alembic(url, "upgrade", "head")
        assert r2.returncode == 0, r2.stderr
        insp = inspect(eng)
        assert "spend_reservations" in insp.get_table_names()


@pytest.mark.no_db_reset
def test_restart_persistence_after_upgrade():
    with tempfile.TemporaryDirectory() as tmp:
        db_file = Path(tmp) / "persist.db"
        url = f"sqlite+pysqlite:///{db_file}"
        assert _run_alembic(url, "upgrade", "head").returncode == 0
        eng1 = create_engine(url)
        with eng1.begin() as conn:
            conn.execute(text("INSERT INTO spend_budgets (id, cumulative_spend_usd) VALUES (1, 0.5)"))
        eng1.dispose()
        eng2 = create_engine(url)
        with eng2.connect() as conn:
            val = conn.execute(text("SELECT cumulative_spend_usd FROM spend_budgets WHERE id=1")).scalar()
            assert float(val) == 0.5