"""Create or update the shared demo account, prompting for its password."""

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules import channels, users
from sources.config import db
from sources.functions import utcnow


def create_demo_user(email, password, channel_name=None):
    """Set the password and demo flag, preserving the account's existing id."""
    existing = users.get_by_email(db, email)
    fields = {
        "password_hash": users.generate_password_hash(password),
        "is_demo": True,
        "updated_at": utcnow(),
    }
    if existing:
        db.users.update_one({"_id": existing["_id"]}, {"$set": fields})
        user_id = existing["_id"]
    else:
        doc = {
            "email": email.strip().lower(),
            "created_at": utcnow(),
            **fields,
        }
        user_id = db.users.insert_one(doc).inserted_id
    if channel_name:
        channels.set_channel(db, user_id, channel_name)
    return user_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True, help="Demo account email")
    parser.add_argument("--channel-name", help="Optional explicit channel name")
    args = parser.parse_args()
    password = getpass.getpass("Demo account password: ")
    if len(password) < 8:
        parser.error("Password must be at least 8 characters.")
    if password != getpass.getpass("Confirm password: "):
        parser.error("Passwords do not match.")
    create_demo_user(args.email, password, args.channel_name)
    print(f"Demo account ready: {args.email.strip().lower()}")


if __name__ == "__main__":
    main()
