"""Seed from local stub manifests. These tests never use the network."""
import json

import pytest

from modules import videos
from scripts import seed_demo


def test_seed_creates_public_non_demo_showcase_and_skips_duplicates(db, tmp_path, make_clip, monkeypatch):
    clip = make_clip(duration=2, size="320x240")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps([{
        "file": str(clip), "title": "Seeded clip", "description": "Description",
        "tags": ["HLS"], "credit": "Creator", "license": "CC BY 3.0",
        "license_url": "https://example.com/license",
    }]), encoding="utf-8")
    processed = []
    monkeypatch.setattr(seed_demo.jobs, "process_video", lambda video_id: processed.append(video_id))

    seeded, skipped = seed_demo.seed_manifest(db, manifest, "showcase@example.com", "Showcase")
    assert (seeded, skipped) == (1, 0)
    assert len(processed) == 1
    owner = db.users.find_one({"email": "showcase@example.com"})
    assert owner["channel"] == {"name": "Showcase", "slug": "showcase"}
    assert owner["password_hash"] is None
    assert owner["is_demo"] is False
    video = db.videos.find_one({"owner_id": owner["_id"]})
    assert video["privacy"] == "public"
    assert video["description"] == "Description"
    assert video["tags"] == ["hls"]
    assert video["credit"] == "Creator"
    assert video["license_url"] == "https://example.com/license"
    assert video["seed_sha256"]

    seed_demo.seed_manifest(db, manifest, "showcase@example.com", "Showcase")
    assert db.videos.count_documents({}) == 1


def test_remote_url_identity_skips_before_downloading(db, tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps([
        {"url": "https://example.com/clip.mp4", "title": "Remote"}
    ]), encoding="utf-8")
    video_id = videos.create_video(db, db.users.insert_one({"email": "showcase@example.com"}).inserted_id,
                                   "Remote", "clip.mp4")
    db.videos.update_one({"_id": video_id}, {"$set": {"seed_url": "https://example.com/clip.mp4"}})
    seeded, skipped = seed_demo.seed_manifest(db, manifest, "showcase@example.com")
    assert (seeded, skipped) == (0, 1)


@pytest.mark.parametrize("entry", [
    {"url": "http://example.com/clip.mp4", "title": "Unsafe"},
    {"url": "file:///tmp/clip.mp4", "title": "File URL"},
    {"file": "/tmp/clip.mp4", "url": "https://example.com/clip.mp4", "title": "Both"},
    {"url": "https://example.com/clip.mp4"},
])
def test_bad_manifest_entries_are_refused(db, tmp_path, entry):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps([entry]), encoding="utf-8")
    with pytest.raises(ValueError):
        seed_demo.seed_manifest(db, manifest, "showcase@example.com")
