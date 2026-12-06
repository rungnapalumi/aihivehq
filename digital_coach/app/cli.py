"""Operational CLI (retention sweeper, spend reservation expiry, legacy DB upgrade)."""

import argparse
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

from app.database import SessionLocal
from app.services.retention import purge_old_conversations
from app.services.spend_control import sweep_expired_reservations

APP_ROOT = Path(__file__).resolve().parents[1]
def _alembic_cmd(args: list[str], database_url: str) -> subprocess.CompletedProcess:
    import os

    env = os.environ.copy()
    env["DATABASE_URL"] = database_url
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(APP_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )


def _alembic_upgrade_head(database_url: str) -> int:
    r = _alembic_cmd(["upgrade", "head"], database_url)
    if r.returncode != 0:
        print(r.stderr[-4000:], file=sys.stderr)
    return r.returncode


def upgrade_legacy() -> int:
    from app.config import settings

    eng = create_engine(settings.database_url)
    insp = inspect(eng)
    tables = set(insp.get_table_names())
    if "coaching_messages" not in tables:
        print("incompatible: missing coaching_messages", file=sys.stderr)
        return 2
    cols = {c["name"] for c in insp.get_columns("coaching_messages")}
    if "idempotency_key" not in cols:
        print("incompatible: coaching_messages.idempotency_key missing", file=sys.stderr)
        return 2

    has_version = "alembic_version" in tables
    if not has_version:
        stamp = "20251206_0001"
        if "spend_reservations" in tables:
            stamp = "20251207_0003"
        elif "session_memory_json" in {c["name"] for c in insp.get_columns("coaching_sessions")}:
            stamp = "20251206_0002"
        r = _alembic_cmd(["stamp", stamp], settings.database_url)
        if r.returncode != 0:
            print((r.stdout + r.stderr)[-3000:], file=sys.stderr)
            return r.returncode

    code = _alembic_upgrade_head(settings.database_url)
    if code != 0:
        return code
    chk = _alembic_cmd(["check"], settings.database_url)
    if chk.returncode != 0:
        print((chk.stdout + chk.stderr)[-3000:], file=sys.stderr)
        return chk.returncode
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="digital_coach")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("retention-purge", help="Delete coaching conversations older than retention window")
    sub.add_parser("sweep-spend-reservations", help="Expire abandoned spend reservations")
    sub.add_parser("upgrade-legacy", help="Upgrade Stage 2/2.5 schema to Alembic head (refuses incompatible)")
    args = parser.parse_args()
    if args.cmd == "upgrade-legacy":
        sys.exit(upgrade_legacy())
    db = SessionLocal()
    try:
        if args.cmd == "retention-purge":
            print({"purged_sessions": purge_old_conversations(db)})
        elif args.cmd == "sweep-spend-reservations":
            print({"expired_reservations": sweep_expired_reservations(db)})
    finally:
        db.close()


if __name__ == "__main__":
    main()