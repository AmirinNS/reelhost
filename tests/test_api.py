"""The e-learning JSON API is keyed, owner-scoped and expiry capped."""
import time
from urllib.parse import parse_qs, urlparse

import pytest

from modules import api_keys, users, videos


@pytest.fixture
def api_client(client, db, ready_video, user_id):
    raw, _ = api_keys.create_key(db, user_id, "Course app")
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + raw
    return client


def _ids(response):
    return [item["id"] for item in response.get_json()["videos"]]


def test_a_key_is_required(client):
    response = client.get("/api/v1/videos")
    assert response.status_code == 401
    assert response.get_json()["code"] == 401
    assert "Bearer" in response.headers["WWW-Authenticate"]


def test_lists_only_the_key_owners_videos(api_client, db, ready_video, user_id):
    other = users.create_user(db, "other@example.com", "password123")
    videos.create_video(db, other, "Other", "clip.mp4")
    response = api_client.get("/api/v1/videos")
    assert response.status_code == 200
    assert _ids(response) == [str(ready_video["_id"])]


def test_get_video_exposes_playback_metadata(api_client, ready_video):
    response = api_client.get(f"/api/v1/videos/{ready_video['_id']}")
    payload = response.get_json()["video"]
    assert response.status_code == 200
    assert payload["status"] == "ready"
    assert payload["duration"] == 20
    assert payload["rungs"] == ["360p", "720p"]
    assert payload["poster_url"].startswith("http://localhost:5000/v/")
    assert api_client.get(payload["poster_url"].removeprefix("http://localhost:5000")).status_code == 200
    assert "source_name" not in payload


def test_cross_user_access_is_404(api_client, db):
    other = users.create_user(db, "other@example.com", "password123")
    other_id = videos.create_video(db, other, "Other", "clip.mp4")
    assert api_client.get(f"/api/v1/videos/{other_id}").status_code == 404
    assert api_client.post(f"/api/v1/videos/{other_id}/links", json={}).status_code == 404


@pytest.mark.parametrize("seconds,code", [(0, 400), (-1, 400), (604801, 400), ("later", 400)])
def test_invalid_expiry_is_rejected(api_client, ready_video, seconds, code):
    response = api_client.post(
        f"/api/v1/videos/{ready_video['_id']}/links", json={"expires_in": seconds}
    )
    assert response.status_code == code


def test_links_play_and_embed_with_the_requested_expiry(api_client, ready_video):
    response = api_client.post(
        f"/api/v1/videos/{ready_video['_id']}/links", json={"expires_in": 3600}
    )
    payload = response.get_json()
    assert response.status_code == 201
    token = parse_qs(urlparse(payload["playlist_url"]).query)["t"][0]
    expires = int(token.split(".")[0])
    assert 3590 <= expires - int(time.time()) <= 3600
    embed = urlparse(payload["embed_url"])
    assert parse_qs(embed.query)["t"][0] == token
    # The API-minted link opens the private embed without a session.
    anonymous = api_client.application.test_client()
    response = anonymous.get(embed.path + "?" + embed.query)
    assert response.status_code == 200
    assert response.headers["Content-Security-Policy"] == "frame-ancestors 'none'"


def test_seven_days_is_accepted(api_client, ready_video):
    response = api_client.post(
        f"/api/v1/videos/{ready_video['_id']}/links", json={"expires_in": 604800}
    )
    assert response.status_code == 201
    token = parse_qs(urlparse(response.get_json()["playlist_url"]).query)["t"][0]
    assert 604790 <= int(token.split(".")[0]) - int(time.time()) <= 604800


def test_links_refuse_a_video_that_is_not_ready(api_client, db, ready_video):
    videos.set_status(db, ready_video["_id"], "processing")
    response = api_client.post(f"/api/v1/videos/{ready_video['_id']}/links", json={})
    assert response.status_code == 409


def test_link_creation_uses_bearer_auth_not_csrf(api_client, ready_video, monkeypatch):
    monkeypatch.setitem(api_client.application.config, "WTF_CSRF_ENABLED", True)
    response = api_client.post(
        f"/api/v1/videos/{ready_video['_id']}/links", json={"expires_in": 60}
    )
    assert response.status_code == 201


def test_revocation_takes_effect_immediately(api_client, db, user_id):
    api_keys.revoke_key(db, user_id, db.api_keys.find_one({})["_id"])
    assert api_client.get("/api/v1/videos").status_code == 401


def test_demo_cannot_use_the_api(client, db):
    user_id = users.create_user(db, "demo@example.com", "password123")
    db.users.update_one({"_id": user_id}, {"$set": {"is_demo": True}})
    raw, _ = api_keys.create_key(db, user_id, "Legacy")
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + raw
    assert client.get("/api/v1/videos").status_code == 403


def test_a_key_whose_owner_was_deleted_is_unauthorized(api_client, db, user_id):
    db.users.delete_one({"_id": user_id})
    response = api_client.get("/api/v1/videos")
    assert response.status_code == 401
