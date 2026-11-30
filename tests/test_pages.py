"""Library page, watch page, privacy and the share dialog."""
import re
import time

from modules import signing, videos


def _token(video_id, seconds=3600):
    return signing.sign(str(video_id), signing.expires_in(seconds))


# ---------- Library ----------

def test_the_library_needs_a_login(client):
    response = client.get("/videos")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_the_library_lists_the_owners_videos(db, owner_client, ready_video):
    videos.set_privacy(db, ready_video["_id"], "unlisted")
    page = owner_client.get("/videos")

    assert page.status_code == 200
    body = page.data.decode()
    assert "Clip" in body
    assert "Ready" in body            # the status pill spells the status out
    assert "Unlisted" in body         # privacy
    assert "0:20" in body             # duration, from the probe
    assert "1 video" in body          # the count
    assert "Delete" in body           # plan step 5: Retry or Delete


def test_the_library_empty_state_offers_an_upload(db, owner_client):
    page = owner_client.get("/videos")
    assert page.status_code == 200
    assert b"No videos yet" in page.data
    assert b"Upload your first video" in page.data


def test_the_library_keeps_other_owners_out(db, client, ready_video):
    client.post("/register", data={"email": "stranger@example.com", "password": "password123"})
    page = client.get("/videos")
    assert page.status_code == 200
    assert b"Clip" not in page.data
    assert b"No videos yet" in page.data


def test_the_library_sorts_by_views_and_title(db, owner_client, ready_video, user_id):
    older = videos.create_video(db, user_id, "Alpha", "clip.mp4")
    videos.set_status(db, older, "ready", duration=5, width=320, height=240, rungs=["240p"])
    videos.set_status(db, ready_video["_id"], "ready", views=9)

    def order(body, first, second):
        # Both views are in the document; check the visible order in each.
        grid, listing = body.split('id="library-list"', 1)
        assert grid.index(first) < grid.index(second)
        assert listing.index(first) < listing.index(second)

    order(owner_client.get("/videos?sort=newest").data.decode(), "Alpha", "Clip")
    order(owner_client.get("/videos?sort=views").data.decode(), "Clip", "Alpha")
    order(owner_client.get("/videos?sort=title").data.decode(), "Alpha", "Clip")


def test_an_unknown_sort_falls_back_to_newest(owner_client, ready_video):
    assert owner_client.get("/videos?sort=nonsense").status_code == 200


# ---------- Watch page ----------

def test_the_owner_sees_the_player_with_tokenised_urls(owner_client, ready_video):
    page = owner_client.get(f"/watch/{ready_video['_id']}")
    assert page.status_code == 200
    body = page.data.decode()
    assert "/hls/master.m3u8?t=" in body
    assert "/media/poster.jpg?t=" in body
    assert "/media/thumbs.vtt?t=" in body
    assert "/media/sprite.jpg?t=" in body
    assert "hls.js" in body                       # pinned player from jsDelivr
    assert 'data-bs-theme="dark"' in body         # the watch page is dark
    assert "360p · 720p" in body                  # the quality ladder in the meta


def test_the_watch_page_counts_a_view(db, owner_client, ready_video):
    owner_client.get(f"/watch/{ready_video['_id']}")
    owner_client.get(f"/watch/{ready_video['_id']}")
    assert videos.get_video(db, ready_video["_id"])["views"] == 2


def test_a_private_video_refuses_a_visitor(client, ready_video):
    response = client.get(f"/watch/{ready_video['_id']}")
    assert response.status_code == 403
    assert b"This link has expired" in response.data


def test_a_private_video_plays_from_a_signed_link(client, ready_video):
    response = client.get(f"/watch/{ready_video['_id']}?t={_token(ready_video['_id'])}")
    assert response.status_code == 200
    assert b"/hls/master.m3u8?t=" in response.data


def test_an_expired_signed_link_is_refused(client, ready_video):
    stale = signing.sign(str(ready_video["_id"]), int(time.time()) - 1)
    response = client.get(f"/watch/{ready_video['_id']}?t={stale}")
    assert response.status_code == 403
    assert b"This link has expired" in response.data


def test_a_public_video_plays_for_a_visitor(db, client, ready_video):
    videos.set_privacy(db, ready_video["_id"], "public")
    assert client.get(f"/watch/{ready_video['_id']}").status_code == 200


def test_an_unlisted_video_opens_from_its_page_address(db, client, ready_video):
    videos.set_privacy(db, ready_video["_id"], "unlisted")
    response = client.get(f"/watch/{ready_video['_id']}")
    assert response.status_code == 200
    # The page mints its own token, so the media URLs work without one.
    assert b"/hls/master.m3u8?t=" in response.data


def test_a_missing_video_is_404(client, db):
    assert client.get("/watch/6748c1f0a1b2c3d4e5f60718").status_code == 404


def test_a_video_that_is_not_ready_shows_its_status(owner_client, db, ready_video):
    videos.set_status(db, ready_video["_id"], "failed", error="ffmpeg stopped early")
    page = owner_client.get(f"/watch/{ready_video['_id']}")
    body = page.data.decode()
    assert page.status_code == 200
    assert "Failed" in body
    assert "ffmpeg stopped early" in body
    assert "Retry transcoding" in body
    assert b"<video" not in page.data          # no player until it is ready
    assert "disabled" in body                    # Share link stays disabled
    assert "Sharing and embeds open once the video is ready." in body


def test_the_rail_lists_the_owners_other_videos(db, owner_client, ready_video, user_id):
    other = videos.create_video(db, user_id, "Lesson 2", "clip.mp4")
    videos.set_status(db, other, "ready", duration=60, width=320, height=240, rungs=["240p"])
    body = owner_client.get(f"/watch/{ready_video['_id']}").data.decode()
    assert "In this library" in body
    assert "Lesson 2" in body


def test_a_visitor_never_sees_the_library_rail(db, client, ready_video):
    videos.set_privacy(db, ready_video["_id"], "public")
    body = client.get(f"/watch/{ready_video['_id']}").data.decode()
    assert "In this library" not in body


# ---------- Privacy ----------

def test_the_owner_saves_a_privacy_change(db, owner_client, ready_video):
    response = owner_client.post(
        f"/videos/{ready_video['_id']}/privacy", data={"privacy": "public"}
    )
    assert response.status_code == 302
    assert videos.get_video(db, ready_video["_id"])["privacy"] == "public"


def test_a_privacy_change_from_the_share_modal_gets_json(owner_client, ready_video):
    response = owner_client.post(
        f"/videos/{ready_video['_id']}/privacy",
        data={"privacy": "unlisted"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert response.status_code == 200
    assert response.get_json() == {"ok": True, "privacy": "unlisted"}


def test_an_unknown_privacy_level_is_refused(db, owner_client, ready_video):
    response = owner_client.post(f"/videos/{ready_video['_id']}/privacy", data={"privacy": "odd"})
    assert response.status_code == 302
    assert videos.get_video(db, ready_video["_id"])["privacy"] == "private"


def test_a_stranger_cannot_change_privacy(db, client, ready_video):
    client.post("/register", data={"email": "stranger@example.com", "password": "password123"})
    response = client.post(f"/videos/{ready_video['_id']}/privacy", data={"privacy": "public"})
    assert response.status_code == 404
    assert videos.get_video(db, ready_video["_id"])["privacy"] == "private"


# ---------- Share dialog ----------

def test_the_share_modal_offers_the_three_expiry_choices(owner_client, ready_video):
    body = owner_client.get(f"/watch/{ready_video['_id']}").data.decode()
    assert "1 hour" in body
    assert "1 day" in body
    assert "7 days" in body
    assert "Link expires in" in body
    assert "Anyone with this link can watch until" in body
    assert "Copy" in body
    # The Embed tab is Phase D, so it is present but disabled.
    assert 'id="tab-embed"' in body
    assert "Embeds arrive in a later update" in body


def test_every_expiry_choice_mints_its_own_valid_link(owner_client, ready_video):
    body = owner_client.get(f"/watch/{ready_video['_id']}").data.decode()
    links = re.findall(r'data-url="[^"]*watch/[^"?]+\?t=([^"]+)"', body)
    assert len(links) == 3
    assert len(set(links)) == 3          # a different token per expiry
    for token in links:
        assert signing.verify(str(ready_video["_id"]), token)


def test_a_share_link_plays_for_a_visitor_without_owner_controls(client, ready_video):
    """A signed link plays with no session and exposes no owner controls."""
    url = f"/watch/{ready_video['_id']}?t={_token(ready_video['_id'])}"

    response = client.get(url)
    assert response.status_code == 200
    assert b"/hls/master.m3u8?t=" in response.data
    assert b'id="share-modal" tabindex' not in response.data
    assert b'id="privacy-form"' not in response.data
    assert b">Delete</button>" not in response.data


# ---------- Upload answered as JSON for the modal ----------

def test_the_upload_modal_gets_json_back(logged_in_client, db, make_clip, sync_queue, fresh_media_root):
    with open(make_clip(duration=2, size="320x240"), "rb") as handle:
        response = logged_in_client.post(
            "/upload",
            data={"file": (handle, "clip.mp4"), "title": "Clip"},
            content_type="multipart/form-data",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["status"] == "queued"
    assert payload["watch_url"].startswith("/watch/")


def test_the_upload_modal_gets_a_plain_rejection(logged_in_client, db, not_a_video, sync_queue):
    with open(not_a_video, "rb") as handle:
        response = logged_in_client.post(
            "/upload",
            data={"file": (handle, "broken.mp4")},
            content_type="multipart/form-data",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
    assert response.status_code == 400
    payload = response.get_json()
    assert payload["ok"] is False
    assert "not a video" in payload["error"]
    assert "media/" not in payload["error"]      # no internal paths
