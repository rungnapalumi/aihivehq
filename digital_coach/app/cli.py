"""Operational CLI (retention sweeper, spend reservation expiry)."""

import argparse

from app.database import SessionLocal
from app.services.retention import purge_old_conversations
from app.services.spend_control import sweep_expired_reservations


def main() -> None:
    parser = argparse.ArgumentParser(prog="digital_coach")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("retention-purge", help="Delete coaching conversations older than retention window")
    sub.add_parser("sweep-spend-reservations", help="Expire abandoned spend reservations")
    args = parser.parse_args()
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