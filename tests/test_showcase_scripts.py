"""Showcase script helpers."""
import json

from scripts.create_demo_user import create_demo_user


def test_demo_user_channel_is_optional_and_explicit(db, monkeypatch):
    monkeypatch.setattr("scripts.create_demo_user.db", db)
    user_id = create_demo_user("demo@example.com", "password123", "Demo Channel")
    user = db.users.find_one({"_id": user_id})
    assert user["channel"] == {"name": "Demo Channel", "slug": "demo-channel"}
    assert user["is_demo"] is True
    user_id = create_demo_user("plain@example.com", "password123")
    assert "channel" not in db.users.find_one({"_id": user_id})


def test_shipped_manifest_is_empty():
    with open("scripts/demo_videos.json", encoding="utf-8") as handle:
        assert json.load(handle) == []
