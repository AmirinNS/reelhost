"""The nightly reset removes only videos owned by demo accounts."""

from modules import users, videos
from scripts import reset_demo


def _video(db, owner_id, title):
    video_id = videos.create_video(db, owner_id, title, "clip.mp4")
    videos.video_dir(video_id).mkdir(parents=True)
    (videos.video_dir(video_id) / "source.mp4").write_bytes(b"source")
    return video_id


def test_reset_removes_demo_videos_and_files_only(db, fresh_media_root):
    demo_id = users.create_user(db, "demo@example.com", "password123")
    owner_id = users.create_user(db, "owner@example.com", "password123")
    db.users.update_one({"_id": demo_id}, {"$set": {"is_demo": True}})
    demo_videos = [_video(db, demo_id, "Demo") for _ in range(2)]
    owner_video = _video(db, owner_id, "Keep")

    removed = reset_demo.reset_demo(db)

    assert removed == 2
    assert db.videos.count_documents({}) == 1
    assert db.videos.find_one()["_id"] == owner_video
    for video_id in demo_videos:
        assert not videos.video_dir(video_id).exists()
    assert videos.video_dir(owner_video).exists()
    assert db.users.count_documents({}) == 2


def test_reset_with_no_demo_videos_is_a_noop(db):
    owner_id = users.create_user(db, "owner@example.com", "password123")
    _video(db, owner_id, "Keep")

    assert reset_demo.reset_demo(db) == 0
    assert db.videos.count_documents({}) == 1
