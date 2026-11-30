"""Who may fetch a video's files, and how the token rides along.

A12: poster, sprite and VTT live beside the source file and are served by their
own route with the same access rule. The original upload is never reachable.
"""
import time

import pytest

from modules import delivery, signing, videos


def _token(video_id, seconds=3600):
    return signing.sign(str(video_id), signing.expires_in(seconds))


# ---------- Access rule ----------

def test_the_owner_fetches_the_master_playlist(owner_client, ready_video):
    response = owner_client.get(f"/v/{ready_video['_id']}/hls/master.m3u8")
    assert response.status_code == 200
    assert response.mimetype == "application/vnd.apple.mpegurl"
    assert b"v360p/index.m3u8" in response.data


def test_a_public_video_plays_for_a_visitor(db, client, ready_video):
    videos.set_privacy(db, ready_video["_id"], "public")
    response = client.get(f"/v/{ready_video['_id']}/hls/master.m3u8")
    assert response.status_code == 200


def test_a_private_video_is_refused_without_a_token(client, ready_video):
    assert client.get(f"/v/{ready_video['_id']}/hls/master.m3u8").status_code == 403


def test_a_private_video_plays_with_a_valid_token(client, ready_video):
    response = client.get(f"/v/{ready_video['_id']}/hls/master.m3u8?t={_token(ready_video['_id'])}")
    assert response.status_code == 200


def test_an_unlisted_video_needs_a_token(client, db, ready_video):
    videos.set_privacy(db, ready_video["_id"], "unlisted")
    assert client.get(f"/v/{ready_video['_id']}/hls/master.m3u8").status_code == 403
    with_token = client.get(
        f"/v/{ready_video['_id']}/hls/master.m3u8?t={_token(ready_video['_id'])}"
    )
    assert with_token.status_code == 200


def test_an_expired_token_is_refused(client, ready_video):
    stale = signing.sign(str(ready_video["_id"]), int(time.time()) - 1)
    assert client.get(f"/v/{ready_video['_id']}/hls/master.m3u8?t={stale}").status_code == 403


def test_a_tampered_token_is_refused(client, ready_video):
    token = _token(ready_video["_id"])
    broken = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert client.get(f"/v/{ready_video['_id']}/hls/master.m3u8?t={broken}").status_code == 403


def test_another_videos_token_is_refused(db, client, ready_video, user_id):
    other_id = videos.create_video(db, user_id, "Other", "clip.mp4")
    token = _token(other_id)
    assert client.get(f"/v/{ready_video['_id']}/hls/master.m3u8?t={token}").status_code == 403


def test_a_missing_video_is_404(client, db):
    missing = "6748c1f0a1b2c3d4e5f60718"
    assert client.get(f"/v/{missing}/hls/master.m3u8").status_code == 404
    assert client.get(f"/v/{missing}/media/poster.jpg").status_code == 404
    assert client.get(f"/watch/{missing}").status_code == 404


def test_a_stranger_cannot_use_the_owners_session(db, client, ready_video):
    client.post("/register", data={"email": "stranger@example.com", "password": "password123"})
    response = client.get(f"/v/{ready_video['_id']}/hls/master.m3u8")
    assert response.status_code == 403


# ---------- Token propagation ----------

def test_the_master_playlist_carries_the_token_into_every_variant(client, ready_video):
    token = _token(ready_video["_id"])
    response = client.get(f"/v/{ready_video['_id']}/hls/master.m3u8?t={token}")
    body = response.data.decode()
    assert f"v360p/index.m3u8?t={token}" in body
    assert f"v720p/index.m3u8?t={token}" in body
    assert "#EXT-X-STREAM-INF" in body


def test_a_variant_playlist_carries_the_token_into_every_segment(client, ready_video):
    token = _token(ready_video["_id"])
    response = client.get(f"/v/{ready_video['_id']}/hls/v360p/index.m3u8?t={token}")
    assert response.status_code == 200
    assert f"seg_00000.ts?t={token}" in response.data.decode()


def test_the_webvtt_carries_the_token_into_the_sprite_uri(client, ready_video):
    token = _token(ready_video["_id"])
    response = client.get(f"/v/{ready_video['_id']}/media/thumbs.vtt?t={token}")
    assert response.status_code == 200
    assert response.mimetype == "text/vtt"
    body = response.data.decode()
    assert f"sprite.jpg?t={token}#xywh=0,0,160,90" in body
    assert f"sprite.jpg?t={token}#xywh=160,0,160,90" in body
    assert "00:00:00.000 --> 00:00:10.000" in body


def test_playlists_are_untouched_without_a_token(owner_client, ready_video):
    body = owner_client.get(f"/v/{ready_video['_id']}/hls/master.m3u8").data.decode()
    assert "?t=" not in body


def test_content_types_are_right(owner_client, ready_video):
    expected = {
        "hls/master.m3u8": "application/vnd.apple.mpegurl",
        "hls/v360p/index.m3u8": "application/vnd.apple.mpegurl",
        "hls/v360p/seg_00000.ts": "video/mp2t",
        "media/poster.jpg": "image/jpeg",
        "media/sprite.jpg": "image/jpeg",
        "media/thumbs.vtt": "text/vtt",
    }
    for filename, mimetype in expected.items():
        response = owner_client.get(f"/v/{ready_video['_id']}/{filename}")
        assert response.status_code == 200, filename
        assert response.mimetype == mimetype, filename


def test_media_is_never_shared_cached(owner_client, ready_video):
    response = owner_client.get(f"/v/{ready_video['_id']}/hls/master.m3u8")
    assert response.headers["Cache-Control"] == "private, no-store"


# ---------- A12: only the three thumbnail files are served ----------

def test_the_source_file_is_never_served(owner_client, ready_video):
    assert owner_client.get(f"/v/{ready_video['_id']}/media/source.mp4").status_code == 404
    assert owner_client.get(f"/v/{ready_video['_id']}/hls/../source.mp4").status_code == 404


def test_the_poster_and_sprite_are_served_with_the_same_rule(client, db, ready_video):
    assert client.get(f"/v/{ready_video['_id']}/media/poster.jpg").status_code == 403
    token = _token(ready_video["_id"])
    assert client.get(f"/v/{ready_video['_id']}/media/poster.jpg?t={token}").status_code == 200
    assert client.get(f"/v/{ready_video['_id']}/media/sprite.jpg?t={token}").status_code == 200
    videos.set_privacy(db, ready_video["_id"], "public")
    assert client.get(f"/v/{ready_video['_id']}/media/poster.jpg").status_code == 200


@pytest.mark.parametrize("filename", [
    "source.mp4",
    "thumbs.vtt.bak",
    "hls/master.m3u8",
    "../media/poster.jpg",
    "..%2fmedia%2fposter.jpg",
    "sub/../poster.jpg",
])
def test_only_the_three_named_files_pass_the_media_route(owner_client, ready_video, filename):
    assert owner_client.get(f"/v/{ready_video['_id']}/media/{filename}").status_code == 404


@pytest.mark.parametrize("filename", [
    "../media/poster.jpg",
    "..%2fmedia%2fposter.jpg",
    "../source.mp4",
    "..%2f..%2fetc%2fpasswd",
    "/etc/passwd",
])
def test_path_traversal_out_of_the_hls_directory_is_refused(owner_client, ready_video, filename):
    # A doubled slash earns a redirect first; following it must still refuse.
    response = owner_client.get(f"/v/{ready_video['_id']}/hls/{filename}", follow_redirects=True)
    assert response.status_code == 404
    assert b"root:" not in response.data
    assert b"the original upload" not in response.data


def test_a_missing_file_inside_the_video_is_404(owner_client, ready_video):
    assert owner_client.get(f"/v/{ready_video['_id']}/hls/nope.m3u8").status_code == 404


# ---------- Pure helpers ----------

def test_with_token_keeps_the_xywh_fragment():
    assert delivery.with_token("sprite.jpg#xywh=0,0,160,90", "T") == "sprite.jpg?t=T#xywh=0,0,160,90"
    assert delivery.with_token("seg.ts?a=1", "T") == "seg.ts?a=1&t=T"
    assert delivery.with_token("seg.ts", "") == "seg.ts"


def test_rewrite_uris_leaves_tags_alone():
    text = "#EXTM3U\n#EXTINF:6.000000,\nseg.ts\n"
    assert delivery.rewrite_uris(text, "T") == "#EXTM3U\n#EXTINF:6.000000,\nseg.ts?t=T\n"
    assert delivery.rewrite_uris(text, "") == text


def test_resolve_rejects_escapes(tmp_path):
    assert delivery.resolve(tmp_path, "a/b.ts") == tmp_path / "a" / "b.ts"
    assert delivery.resolve(tmp_path, "../escape.ts") is None
    assert delivery.resolve(tmp_path, "/etc/passwd") is None


def test_rewrite_uris_keeps_webvtt_header_and_cue_timings_valid():
    text = (
        "WEBVTT\n\n"
        "00:00:00.000 --> 00:00:10.000\nsprite.jpg#xywh=0,0,160,90\n\n"
        "00:00:10.000 --> 00:00:20.000\nsprite.jpg#xywh=160,0,160,90\n"
    )
    assert delivery.rewrite_uris(text, "T") == (
        "WEBVTT\n\n"
        "00:00:00.000 --> 00:00:10.000\nsprite.jpg?t=T#xywh=0,0,160,90\n\n"
        "00:00:10.000 --> 00:00:20.000\nsprite.jpg?t=T#xywh=160,0,160,90\n"
    )
