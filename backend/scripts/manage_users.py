"""Apply database migrations and manage Admin/User accounts.

  python scripts/manage_users.py migrate
  python scripts/manage_users.py create --username alice --role admin
  python scripts/manage_users.py set-password --username alice

Passwords are read interactively and are never accepted as command-line arguments.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.auth_service import ROLES, create_user, set_password
from app.services.migration_service import apply_migrations


def _read_password() -> str:
    first = getpass.getpass("Password: ")
    second = getpass.getpass("Repeat password: ")
    if first != second:
        raise SystemExit("Passwords do not match.")
    return first


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="Apply pending SQL migrations.")
    create = commands.add_parser("create", help="Create an account.")
    create.add_argument("--username", required=True)
    create.add_argument("--role", required=True, choices=ROLES)
    reset = commands.add_parser("set-password", help="Change an account password.")
    reset.add_argument("--username", required=True)
    args = parser.parse_args()

    applied = apply_migrations()
    if args.command == "migrate":
        print(f"Applied: {', '.join(applied)}" if applied else "Database is up to date.")
        return
    try:
        if args.command == "create":
            user = create_user(args.username, _read_password(), args.role)
            print(f"Created {user.role} account {user.username!r} (id {user.id}).")
        else:
            set_password(args.username, _read_password())
            print(f"Password updated for {args.username!r}.")
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
