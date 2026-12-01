"""Shared demo accounts have tighter upload limits than normal accounts."""

import pytest

from modules import users, videos

DEMO_EMAIL = "demo@example.com"
PASSWORD = "password123"


@pytest.fixture
def demo_client(client, db):
    user_id = users.create_user(db, DEMO_EMAIL, PASSWORD)
    db.users.update_one({"_id": user_id}, {"$set": {"is_demo": True}})
    client.post("/login", data={"email": DEMO_EMAIL, "password": PASSWORD})
    return client


def _upload(client, path, title="Clip"):
    with open(path, "rb") as handle:
        return client.post("/upload", data={"file": (handle, path.name), "title": title},
                           content_type="multipart/form-data")


def test_demo_banner_shows_limits(demo_client):
    page = demo_client.get("/upload")
    assert page.status_code == 200
    assert b"Demo account: up to 3 videos, 20 MB and 60 seconds each." in page.data
    assert b"Uploads are cleared every night." in page.data
    assert b"up to 20 MB each" in page.data


def test_demo_cannot_upload_a_fourth_video(demo_client, db, make_clip):
    demo_id = users.get_by_email(db, DEMO_EMAIL)["_id"]
    for _ in range(3):
        videos.create_video(db, demo_id, "Existing", "clip.mp4")

    response = _upload(demo_client, make_clip(duration=2))

    assert response.status_code == 400
    assert b"up to 3 videos" in response.data
    assert db.videos.count_documents({}) == 3


def test_demo_file_over_size_limit_is_removed(
    demo_client, db, make_clip, fresh_media_root
):
    clip = make_clip(duration=1)
    with open(clip, "ab") as handle:
        handle.truncate(21 * 1024 * 1024)

    response = _upload(demo_client, clip)

    assert response.status_code == 400
    assert b"20 MB or smaller" in response.data
    assert db.videos.count_documents({}) == 0
    assert list(fresh_media_root.glob("*")) == []


def test_demo_duration_limit_removes_file_and_document(
    demo_client, db, make_clip, fresh_media_root
):
    response = _upload(demo_client, make_clip(duration=61, size="160x120", rate=5))

    assert response.status_code == 400
    assert b"60 seconds or shorter" in response.data
    assert db.videos.count_documents({}) == 0
    assert list(fresh_media_root.glob("*")) == []


def test_non_demo_keeps_normal_limits(logged_in_client, db, make_clip, fresh_media_root, sync_queue):
    clip = make_clip(duration=61, size="160x120", rate=5)
    with open(clip, "ab") as handle:
        handle.truncate(21 * 1024 * 1024)

    response = _upload(logged_in_client, clip)

    # The normal limit is still 2 GB, so the demo size/duration caps do not apply.
    assert response.status_code == 302
    video = db.videos.find_one({})
    assert video["status"] == "ready"
    assert video["duration"] > 60


def test_demo_upload_context_uses_smaller_limit(demo_client):
    page = demo_client.get("/upload")
    assert b"up to 3 videos, 20 MB and 60 seconds each" in page.data


def test_demo_cannot_make_a_video_public(demo_client, db):
    demo_id = users.get_by_email(db, DEMO_EMAIL)["_id"]
    video_id = videos.create_video(db, demo_id, "Mine", "clip.mp4")

    response = demo_client.post(f"/videos/{video_id}/privacy", data={"privacy": "public"})

    assert response.status_code == 403
    assert db.videos.find_one({"_id": video_id})["privacy"] != "public"


def test_demo_share_links_are_capped_at_one_hour(demo_client, db):
    demo_id = users.get_by_email(db, DEMO_EMAIL)["_id"]
    video_id = videos.create_video(db, demo_id, "Mine", "clip.mp4")
    videos.set_status(db, video_id, "ready", duration=5.0, width=320, height=240, rungs=["360p"])

    page = demo_client.get(f"/watch/{video_id}")

    assert page.status_code == 200
    assert b"1 hour" in page.data
    assert b"7 days" not in page.data
    assert b"1 day" not in page.data


def test_demo_share_dialog_disables_public(demo_client, db):
    demo_id = users.get_by_email(db, DEMO_EMAIL)["_id"]
    video_id = videos.create_video(db, demo_id, "Mine", "clip.mp4")
    videos.set_status(db, video_id, "ready", duration=5.0, width=320, height=240, rungs=["360p"])

    page = demo_client.get(f"/watch/{video_id}")

    assert b"Not available on the demo account." in page.data
