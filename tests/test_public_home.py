"""The public grid only lists ready public videos."""
import re

from modules import videos


def test_public_home_excludes_private_unlisted_and_unready(db, client, ready_video, user_id):
    public = videos.create_video(db, user_id, "Public clip", "clip.mp4")
    videos.set_status(db, public, "ready", privacy="public", duration=20)
    private = videos.create_video(db, user_id, "Private clip", "clip.mp4")
    videos.set_status(db, private, "ready", privacy="private")
    unlisted = videos.create_video(db, user_id, "Unlisted clip", "clip.mp4")
    videos.set_status(db, unlisted, "ready", privacy="unlisted")
    pending = videos.create_video(db, user_id, "Pending clip", "clip.mp4")
    videos.set_status(db, pending, "queued", privacy="public")

    response = client.get("/")
    assert response.status_code == 200
    body = response.data.decode()
    assert "Public clip" in body
    assert "Private clip" not in body
    assert "Unlisted clip" not in body
    assert "Pending clip" not in body


def test_home_filters_tags_and_sorts(db, client, ready_video, user_id):
    videos.set_status(db, ready_video["_id"], "ready", privacy="public", views=2)
    popular = videos.create_video(db, user_id, "Popular", "clip.mp4")
    videos.set_status(db, popular, "ready", privacy="public", views=10, tags=["Flask"])
    other = videos.create_video(db, user_id, "Other", "clip.mp4")
    videos.set_status(db, other, "ready", privacy="public", tags=["hls"])
    body = client.get("/?tag=flask").data.decode()
    assert "Popular" in body and "Other" not in body and "Clip" not in body
    newest = client.get("/?sort=newest").data.decode()
    assert newest.index("Other") < newest.index("Popular")
    viewed = client.get("/?sort=views").data.decode()
    assert viewed.index("Popular") < viewed.index("Other")


def test_home_loads_24_at_a_time(db, client, user_id):
    ids = []
    for number in range(25):
        video_id = videos.create_video(db, user_id, f"Clip {number:02d}", "clip.mp4")
        videos.set_status(db, video_id, "ready", privacy="public")
        ids.append(video_id)
    first = client.get("/").data.decode()
    second = client.get("/?page=2").data.decode()
    titles = re.findall(r"<h3><a[^>]*>(Clip \d+)</a>", first)
    assert len(titles) == 24
    assert "Clip 24" in titles and "Clip 00" not in titles
    assert "Load more" in first
    second_titles = re.findall(r"<h3><a[^>]*>(Clip \d+)</a>", second)
    assert second_titles == ["Clip 00"]


def test_home_empty_state(db, client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"No public videos yet" in response.data
    assert b"Self-hosted video streaming, built with Flask, ffmpeg and HLS" in response.data


def test_an_absurd_page_number_does_not_error(client):
    assert client.get("/?page=99999999999999999999999").status_code == 200
