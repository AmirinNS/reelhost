"""Seed public showcase videos from a JSON manifest. No manifest ships by default."""
import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

from werkzeug.datastructures import FileStorage

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules import jobs, users, videos
from sources.config import db


def _validate_entry(entry):
    if not isinstance(entry, dict) or not (entry.get("title") or "").strip():
        raise ValueError("Every entry needs a title.")
    if bool(entry.get("url")) == bool(entry.get("file")):
        raise ValueError("Every entry needs exactly one of url or file.")
    if entry.get("url"):
        parsed = urlsplit(entry["url"])
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("Download URLs must use https.")
    if entry.get("file") and not Path(entry["file"]).is_file():
        raise ValueError("The local file does not exist.")


def _download(entry, directory):
    if entry.get("file"):
        destination = Path(directory) / "source.mp4"
        shutil.copyfile(entry["file"], destination)
        return destination
    suffix = Path(urlsplit(entry["url"]).path).suffix.lower() or ".mp4"
    destination = Path(directory) / f"source{suffix}"
    with urlopen(entry["url"], timeout=60) as response, open(destination, "wb") as handle:
        shutil.copyfileobj(response, handle)
    return destination


def seed_manifest(db, manifest_path, owner_email, channel_name=None):
    """Seed each new entry, returning (seeded, skipped) counts."""
    entries = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise TypeError("The manifest must be a JSON list.")
    owner_id = users.ensure_showcase_account(db, owner_email, channel_name)
    seeded = skipped = 0
    for entry in entries:
        _validate_entry(entry)
        identity = {"seed_url": entry["url"]} if entry.get("url") else {
            "seed_sha256": hashlib.sha256(Path(entry["file"]).read_bytes()).hexdigest()
        }
        if db.videos.find_one({**identity, "owner_id": owner_id}, {"_id": 1}):
            skipped += 1
            continue
        with tempfile.TemporaryDirectory(prefix="reelhost-seed-") as directory:
            source = _download(entry, directory)
            with open(source, "rb") as handle:
                video_id, _ = videos.save_upload(
                    db, owner_id, entry["title"].strip(),
                    FileStorage(handle, filename=source.name),
                    max_bytes=2 * 1024 * 1024 * 1024, tags=entry.get("tags"),
                )
            videos.set_details(
                db, video_id, entry["title"], entry.get("description", ""),
                entry.get("tags"), entry.get("credit", ""), entry.get("license", ""),
                entry.get("license_url", ""),
            )
            db.videos.update_one(
                {"_id": video_id},
                {"$set": {**identity, "privacy": "public", "duration": 0,
                          "source_name": entry.get("file") or entry["url"]}},
            )
            jobs.process_video(video_id)
        seeded += 1
    return seeded, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--owner-email", required=True)
    parser.add_argument("--channel-name")
    args = parser.parse_args()
    seeded, skipped = seed_manifest(db, args.manifest, args.owner_email, args.channel_name)
    print(f"Seeded {seeded} video{'s' if seeded != 1 else ''}; skipped {skipped}.")


if __name__ == "__main__":
    main()
