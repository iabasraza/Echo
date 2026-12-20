"""Local maintenance CLI for Echo SQLite backups and profile deletion.

Usage (from backend/):
  python scripts/manage_data.py backup --dest data/profiles/echo-backup.db
  python scripts/manage_data.py delete-profile --profile-id <id>
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Database
from app.main import DEFAULT_DATABASE
from app.maintenance import backup_database, delete_profile_data
from app.retrieval import RetrievalService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Echo data maintenance utility")
    parser.add_argument("--db", type=Path, default=DEFAULT_DATABASE, help="Path to echo.db")
    subparsers = parser.add_subparsers(dest="command", required=True)

    backup_cmd = subparsers.add_parser("backup", help="Create a consistent SQLite backup")
    backup_cmd.add_argument("--dest", type=Path, required=True, help="Backup file path")

    delete_cmd = subparsers.add_parser("delete-profile", help="Permanently delete a profile and its records")
    delete_cmd.add_argument("--profile-id", required=True, help="Profile ID to delete")

    args = parser.parse_args(argv)
    if args.command == "backup":
        path = backup_database(args.db, args.dest)
        print(f"Backup written to {path} (mode 0600).")
        return 0

    if args.command == "delete-profile":
        database = Database(args.db)
        database.initialize()
        retrieval = RetrievalService(database)
        try:
            deleted = delete_profile_data(database, retrieval, args.profile_id)
        finally:
            database.engine.dispose()
        if not deleted:
            print("Profile not found.", file=sys.stderr)
            return 1
        print(f"Deleted profile {args.profile_id} and associated records.")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
