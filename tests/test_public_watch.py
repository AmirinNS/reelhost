"""Viewer watch page, session-deduplicated views and the Up next rail."""
from modules import videos


def test_a_view_counts_once_per_browser_session(db, client, ready_video):
    videos.set_privacy(db, ready_video["_id"], "public")
    url = f"/watch/{ready_video['_id']}"
    for _ in range(3):
        assert client.get(url).status_code == 200
    assert videos.get_video(db, ready_video["_id"])["views"] == 1
    with client.session_transaction() as session:
        session.clear()
    client.get(url)
    assert videos.get_video(db, ready_video["_id"])["views"] == 2


def test_up_next_puts_tag_matches_first_then_popular(db, client, ready_video, user_id):
    videos.set_status(db, ready_video["_id"], "ready", privacy="public", tags=["hls"])
    popular = videos.create_video(db, user_id, "Popular", "clip.mp4")
    videos.set_status(db, popular, "ready", privacy="public", views=100)
    related = videos.create_video(db, user_id, "Related", "clip.mp4")
    videos.set_status(db, related, "ready", privacy="public", views=1, tags=["hls"])
    secret = videos.create_video(db, user_id, "Secret", "clip.mp4")
    videos.set_status(db, secret, "ready", privacy="private", views=200)

    body = client.get(f"/watch/{ready_video['_id']}").data.decode()
    rail = body.split('<h2>Up next</h2>', 1)[1]
    assert rail.index("Related") < rail.index("Popular")
    assert "Secret" not in rail
    assert "In this library" not in body
    assert 'id="share-modal"' not in body
    assert "Edit details" not in body
    assert "Delete" not in body


def test_up_next_caps_at_twelve(db, client, ready_video, user_id):
    videos.set_privacy(db, ready_video["_id"], "public")
    for number in range(15):
        video_id = videos.create_video(db, user_id, f"Next {number:02d}", "clip.mp4")
        videos.set_status(db, video_id, "ready", privacy="public")
    body = client.get(f"/watch/{ready_video['_id']}").data.decode()
    rail = body.split('<h2>Up next</h2>', 1)[1]
    assert rail.count("/watch/") == 12


def test_credit_line_links_to_the_licence(db, client, ready_video):
    videos.set_details(db, ready_video["_id"], "Clip", credit="Blender Foundation",
                       license="CC BY 3.0", license_url="https://example.com/license")
    videos.set_privacy(db, ready_video["_id"], "public")
    body = client.get(f"/watch/{ready_video['_id']}").data.decode()
    assert "Blender Foundation" in body
    assert "CC BY 3.0" in body
    assert 'href="https://example.com/license"' in body


def test_public_watch_page_is_indexable(db, client, ready_video):
    videos.set_privacy(db, ready_video["_id"], "public")
    response = client.get(f"/watch/{ready_video['_id']}")
    assert b'name="robots" content="index,follow"' in response.data
