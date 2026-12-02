"""Mint an API key for an existing non-demo account."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules import api_keys, users
from sources.config import db


def mint_key(db, email, label="coursedeck"):
    """Return a new raw API key, or raise ValueError for an ineligible account."""
    account = users.get_by_email(db, email)
    if account is None:
        raise ValueError(f"No account found for {email.strip().lower()}.")
    if account.get("is_demo"):
        raise ValueError("Demo accounts cannot have API keys.")
    raw, _ = api_keys.create_key(db, account["_id"], label)
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True, help="Existing account email")
    parser.add_argument("--label", default="coursedeck", help="API key label")
    args = parser.parse_args()
    try:
        raw = mint_key(db, args.email, args.label)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print("This key is shown once. Store it securely.", file=sys.stderr)
    print(raw)
    return 0


if __name__ == "__main__":
    sys.exit(main())
