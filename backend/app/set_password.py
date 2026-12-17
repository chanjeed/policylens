"""Set a local demo password from an interactive terminal."""

import argparse
from getpass import getpass
import sys

from sqlalchemy import select

from app.database.models import User
from app.database.session import SessionLocal
from app.services.auth import end_sessions, hash_password


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("An interactive terminal is required")
    password = getpass("New password: ")
    if not 16 <= len(password) <= 256 or password != getpass("Confirm password: "):
        parser.error("Enter matching passwords of 16 to 256 characters")
    with SessionLocal.begin() as db:
        user = db.scalar(select(User).where(User.username == args.username).with_for_update())
        if user is None:
            parser.error("Unknown username")
        user.password_hash = hash_password(password)
        end_sessions(db, user.account)


if __name__ == "__main__":
    main()
