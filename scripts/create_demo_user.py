"""Create or update the shared demo account, prompting for its password."""

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules import users
from sources.config import db
from sources.functions import utcnow


def create_demo_user(email, password):
    """Set the password and demo flag, preserving the account's existing id."""
    existing = users.get_by_email(db, email)
    fields = {
        "password_hash": users.generate_password_hash(password),
        "is_demo": True,
        "updated_at": utcnow(),
    }
    if existing:
        db.users.update_one({"_id": existing["_id"]}, {"$set": fields})
        return existing["_id"]
    doc = {
        "email": email.strip().lower(),
        "created_at": utcnow(),
        **fields,
    }
    return db.users.insert_one(doc).inserted_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True, help="Demo account email")
    args = parser.parse_args()
    password = getpass.getpass("Demo account password: ")
    if len(password) < 8:
        parser.error("Password must be at least 8 characters.")
    if password != getpass.getpass("Confirm password: "):
        parser.error("Passwords do not match.")
    create_demo_user(args.email, password)
    print(f"Demo account ready: {args.email.strip().lower()}")


if __name__ == "__main__":
    main()
