"""Full-text search stays inside the public showcase."""
from modules import videos


def test_search_matches_title_description_and_tags(db, client, ready_video):
    videos.set_details(db, ready_video["_id"], "Flask lesson", "A streaming tutorial", ["video"])
    videos.set_privacy(db, ready_video["_id"], "public")
    for query in ("Flask", "streaming", "video"):
        response = client.get("/search", query_string={"q": query})
        assert response.status_code == 200
        assert b"Flask lesson" in response.data
        assert b"Results for" in response.data


def test_search_never_lists_non_public_videos(db, client, ready_video, user_id):
    videos.set_details(db, ready_video["_id"], "Secret needle", tags=[])
    videos.set_status(db, ready_video["_id"], "failed")
    for privacy in ("private", "unlisted", "public"):
        video_id = videos.create_video(db, user_id, f"{privacy} needle", "clip.mp4")
        videos.set_status(db, video_id, "ready", privacy=privacy)
    body = client.get("/search?q=needle").data.decode()
    assert "public needle" in body
    assert "private needle" not in body
    assert "unlisted needle" not in body
    assert "Secret needle" not in body


def test_empty_search_redirects_home(client):
    assert client.get("/search?q=  ").status_code == 302
    assert client.get("/search").headers["Location"].endswith("/")


def test_search_caps_the_query(client, ready_video):
    response = client.get("/search", query_string={"q": "x" * 150})
    assert response.status_code == 200
    assert "x" * 100 in response.data.decode()
    assert "x" * 101 not in response.data.decode()


def test_search_empty_state(client):
    response = client.get("/search?q=missing")
    assert b"No videos found" in response.data
    assert b"Clear the search" in response.data
