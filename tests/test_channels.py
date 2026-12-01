"""Explicit, unique channel identities and the public channel grid."""
import pytest
from pymongo.errors import DuplicateKeyError

from modules import channels, users, videos


def test_channels_are_explicit_and_unique(db, user_id):
    channel = channels.set_channel(db, user_id, "My Channel")
    assert channel == {"name": "My Channel", "slug": "my-channel"}
    other = users.create_user(db, "other@example.com", "password123")
    with pytest.raises(DuplicateKeyError):
        channels.set_channel(db, other, "My Channel")
    with pytest.raises(ValueError):
        channels.set_channel(db, user_id, "!!!")


def test_users_without_a_channel_have_no_link(db, client, user_id, ready_video):
    videos.set_privacy(db, ready_video["_id"], "public")
    body = client.get(f"/watch/{ready_video['_id']}").data.decode()
    assert 'href="/c/' not in body
    owner = db.users.find_one({"_id": user_id})
    assert "channel" not in owner


def test_channel_lists_only_its_public_ready_videos(db, client, user_id, ready_video):
    channels.set_channel(db, user_id, "My Channel")
    videos.set_status(db, ready_video["_id"], "ready", privacy="public")
    other = videos.create_video(db, user_id, "Private", "clip.mp4")
    videos.set_status(db, other, "ready", privacy="private")
    other_owner = users.create_user(db, "other@example.com", "password123")
    channels.set_channel(db, other_owner, "Other")
    stranger = videos.create_video(db, other_owner, "Stranger", "clip.mp4")
    videos.set_status(db, stranger, "ready", privacy="public")

    response = client.get("/c/my-channel")
    body = response.data.decode()
    assert response.status_code == 200
    assert "My Channel" in body
    assert "1 video" in body
    assert "Clip" in body and "Private" not in body and "Stranger" not in body
    watch = client.get(f"/watch/{ready_video['_id']}").data.decode()
    assert 'href="/c/my-channel"' in watch


def test_unknown_channel_is_404(client):
    assert client.get("/c/unknown").status_code == 404
