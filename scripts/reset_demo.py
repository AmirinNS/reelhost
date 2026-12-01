"""Delete all videos owned by demo accounts. Safe to run on a nightly schedule."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules import videos
from sources.config import db


def reset_demo(db):
    """Remove demo-owned documents and media directories; return the count."""
    owner_ids = [user["_id"] for user in db.users.find({"is_demo": True}, {"_id": 1})]
    removed = 0
    for video in db.videos.find({"owner_id": {"$in": owner_ids}}, {"_id": 1}):
        removed += videos.delete_video(db, video["_id"])
    return removed


def main():
    removed = reset_demo(db)
    print(f"Removed {removed} demo video{'s' if removed != 1 else ''}.")


if __name__ == "__main__":
    main()
