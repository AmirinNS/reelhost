"""Tag limits and owner-only detail editing."""
from modules import videos


def test_tags_are_trimmed_lowercased_deduplicated_and_limited():
    tags = ["  Flask ", "HLS", "flask", "x" * 30, "one", "two", "three"]
    assert videos.normalize_tags(tags) == ["flask", "hls", "x" * 24, "one", "two"]
    assert videos.normalize_tags(None) == []
    assert videos.normalize_tags("not a list") == []


def test_details_save_title_description_and_tags(db, owner_client, ready_video):
    response = owner_client.post(
        f"/videos/{ready_video['_id']}/details",
        data={"title": "New title", "description": "A description",
              "tags": "Flask, HLS, flask", "credit": "Creator",
              "license": "CC BY 3.0", "license_url": "https://example.com/license"},
    )
    assert response.status_code == 302
    video = videos.get_video(db, ready_video["_id"])
    assert video["title"] == "New title"
    assert video["description"] == "A description"
    assert video["tags"] == ["flask", "hls"]
    assert video["credit"] == "Creator"
    assert video["license"] == "CC BY 3.0"
    assert video["license_url"] == "https://example.com/license"


def test_an_unsafe_license_url_is_never_stored(db, owner_client, ready_video):
    owner_client.post(
        f"/videos/{ready_video['_id']}/details",
        data={"license_url": "javascript:alert(1)"},
    )
    assert videos.get_video(db, ready_video["_id"])["license_url"] == ""


def test_details_are_owner_only(client, db, ready_video):
    assert client.post(f"/videos/{ready_video['_id']}/details", data={}).status_code == 302
    client.post("/register", data={"email": "stranger@example.com", "password": "password123"})
    assert client.post(f"/videos/{ready_video['_id']}/details", data={}).status_code == 404
    assert videos.get_video(db, ready_video["_id"])["title"] == "Clip"


def test_upload_saves_tags(db, logged_in_client, make_clip, sync_queue, fresh_media_root):
    with open(make_clip(duration=2, size="320x240"), "rb") as handle:
        response = logged_in_client.post(
            "/upload", data={"file": (handle, "clip.mp4"), "title": "Clip", "tags": "Flask, HLS"},
            content_type="multipart/form-data", headers={"X-Requested-With": "XMLHttpRequest"},
        )
    assert response.status_code == 200
    assert db.videos.find_one()["tags"] == ["flask", "hls"]
