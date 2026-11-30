"""Upload to ready, end to end, with a synchronous queue on fakeredis."""

import shutil

import fakeredis
import pytest
import redis
from rq import Queue

import reelhost
from modules import videos

CLIP_SIZE = "640x480"


@pytest.fixture
def sync_queue(monkeypatch):
    """Run jobs inline instead of handing them to a worker."""
    queue = Queue(is_async=False, connection=fakeredis.FakeStrictRedis())
    monkeypatch.setattr(reelhost, "queue", queue)
    return queue


def _upload(client, path, title="Clip"):
    with open(path, "rb") as handle:
        data = {"file": (handle, path.name), "title": title}
        return client.post("/upload", data=data, content_type="multipart/form-data")


def test_upload_requires_login(client):
    response = client.get("/upload")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_upload_page_lists_the_owners_videos_with_retry_and_delete(
    logged_in_client, db, make_clip, sync_queue
):
    _upload(logged_in_client, make_clip(duration=2, size=CLIP_SIZE))

    page = logged_in_client.get("/upload")
    assert page.status_code == 200
    assert b"Retry" in page.data
    assert b"Delete" in page.data
    assert b"ready" in page.data


def test_upload_reaches_ready(logged_in_client, db, make_clip, sync_queue):
    response = _upload(logged_in_client, make_clip(duration=12, size=CLIP_SIZE))
    assert response.status_code == 302

    video = db.videos.find_one({})
    assert video["status"] == "ready"
    assert video["rungs"] == ["360p", "480p"]
    assert video["duration"] == pytest.approx(12.0, abs=0.2)
    assert (video["width"], video["height"]) == (640, 480)

    hls = videos.hls_dir(video["_id"])
    master = (hls / "master.m3u8").read_text(encoding="utf-8")
    assert "v360p/index.m3u8" in master
    assert "v480p/index.m3u8" in master
    assert master.count("#EXT-X-STREAM-INF") == 2

    for rung in video["rungs"]:
        assert list((hls / f"v{rung}").glob("seg_*.ts"))
        playlist = (hls / f"v{rung}" / "index.m3u8").read_text(encoding="utf-8")
        assert "#EXT-X-ENDLIST" in playlist
        assert "#EXT-X-PLAYLIST-TYPE:VOD" in playlist
        assert "#EXT-X-TARGETDURATION:6" in playlist
        assert "#EXTINF:6.000000," in playlist

    directory = videos.video_dir(video["_id"])
    assert (directory / "poster.jpg").exists()
    assert (directory / "sprite.jpg").exists()
    assert (directory / "thumbs.vtt").exists()
    assert (directory / "source.mp4").exists()


def test_a_video_without_audio_reaches_ready(logged_in_client, db, make_clip, sync_queue):
    response = _upload(logged_in_client, make_clip("silent.mp4", duration=8, size=CLIP_SIZE, audio=False))
    assert response.status_code == 302

    video = db.videos.find_one({})
    assert video["status"] == "ready"
    master = (videos.hls_dir(video["_id"]) / "master.m3u8").read_text(encoding="utf-8")
    assert "mp4a" not in master


def test_a_corrupt_file_is_rejected_at_upload(
    logged_in_client, db, not_a_video, sync_queue, fresh_media_root
):
    response = _upload(logged_in_client, not_a_video)

    assert response.status_code == 400
    assert b"not a video reelhost can read" in response.data
    assert b"media/" not in response.data   # no internal paths in user-facing errors
    assert db.videos.count_documents({}) == 0
    assert list(fresh_media_root.glob("*")) == []


def test_a_file_with_no_extension_is_rejected_at_upload(
    logged_in_client, db, make_clip, sync_queue, fresh_media_root
):
    clip = make_clip(duration=2, size=CLIP_SIZE)
    nameless = clip.with_name("noextension")
    nameless.write_bytes(clip.read_bytes())

    response = _upload(logged_in_client, nameless)

    assert response.status_code == 400
    assert b"no extension" in response.data
    assert db.videos.count_documents({}) == 0


def test_an_oversized_upload_is_rejected_before_it_is_written(
    logged_in_client, db, make_clip, sync_queue, fresh_media_root, monkeypatch
):
    monkeypatch.setattr(reelhost, "MAX_UPLOAD_MB", 0)

    response = _upload(logged_in_client, make_clip(duration=2, size=CLIP_SIZE))

    assert response.status_code == 400
    assert b"MB or smaller" in response.data
    assert db.videos.count_documents({}) == 0
    assert list(fresh_media_root.glob("*")) == []


def test_an_empty_submission_is_rejected(logged_in_client, db, sync_queue):
    response = logged_in_client.post("/upload", data={"title": "Clip"},
                                    content_type="multipart/form-data")
    assert response.status_code == 400
    assert db.videos.count_documents({}) == 0


def test_retry_after_a_failure_reaches_ready(
    logged_in_client, db, make_clip, not_a_video, sync_queue
):
    response = _upload(logged_in_client, make_clip(duration=6, size=CLIP_SIZE))
    assert response.status_code == 302
    video = db.videos.find_one({})
    assert video["status"] == "ready"

    # Break the source and retry: the job must fail with a readable message.
    videos.source_path(video["_id"], video["source_ext"]).write_text(
        "not a video", encoding="utf-8"
    )
    assert logged_in_client.post(f"/videos/{video['_id']}/retry").status_code == 302
    video = db.videos.find_one({})
    assert video["status"] == "failed"
    assert video["error"]

    # Restore the source and retry again: it must reach ready.
    shutil.copy(make_clip(duration=6, size=CLIP_SIZE),
                videos.source_path(video["_id"], video["source_ext"]))
    assert logged_in_client.post(f"/videos/{video['_id']}/retry").status_code == 302
    assert db.videos.find_one({})["status"] == "ready"


def test_retry_while_processing_is_refused(
    logged_in_client, db, make_clip, sync_queue
):
    _upload(logged_in_client, make_clip(duration=2, size=CLIP_SIZE))
    video_id = db.videos.find_one({})["_id"]
    videos.set_status(db, video_id, "processing")

    response = logged_in_client.post(f"/videos/{video_id}/retry", follow_redirects=True)

    assert response.status_code == 200
    assert b"already being processed" in response.data
    assert db.videos.find_one({})["status"] == "processing"


def test_delete_removes_the_video_and_its_files(logged_in_client, db, make_clip, sync_queue):
    _upload(logged_in_client, make_clip(duration=2, size=CLIP_SIZE))
    video = db.videos.find_one({})
    directory = videos.video_dir(video["_id"])
    assert directory.exists()

    response = logged_in_client.post(f"/videos/{video['_id']}/delete")

    assert response.status_code == 302
    assert db.videos.count_documents({}) == 0
    assert not directory.exists()


def test_retry_and_delete_reject_a_stranger(
    client, db, make_clip, sync_queue, fresh_media_root
):
    client.post("/register", data={"email": "owner@example.com", "password": "password123"})
    _upload(client, make_clip(duration=2, size=CLIP_SIZE))
    video_id = db.videos.find_one({})["_id"]

    client.get("/logout")
    client.post("/register",
                data={"email": "stranger@example.com", "password": "password123"})

    assert client.post(f"/videos/{video_id}/delete").status_code == 404
    assert client.post(f"/videos/{video_id}/retry").status_code == 404
    assert db.videos.count_documents({}) == 1
    assert videos.video_dir(video_id).exists()


class _DownQueue:
    """A queue whose broker is unreachable."""

    def enqueue(self, *args, **kwargs):
        raise redis.exceptions.ConnectionError("Error 61 connecting to localhost:6379")


def test_upload_with_the_queue_down_marks_the_video_failed(
    logged_in_client, db, make_clip, monkeypatch, fresh_media_root
):
    monkeypatch.setattr(reelhost, "queue", _DownQueue())
    clip = make_clip("q.mp4", size=CLIP_SIZE, duration=2)

    response = _upload(logged_in_client, clip)

    assert response.status_code == 302
    video = db.videos.find_one({})
    assert video["status"] == "failed"
    assert "queue" in video["error"]


def test_retry_with_the_queue_down_marks_the_video_failed(
    logged_in_client, db, make_clip, sync_queue, monkeypatch
):
    _upload(logged_in_client, make_clip("q.mp4", size=CLIP_SIZE, duration=2))
    video = db.videos.find_one({})
    videos.set_status(db, video["_id"], "failed", error="ffmpeg stopped")
    monkeypatch.setattr(reelhost, "queue", _DownQueue())

    response = logged_in_client.post(f"/videos/{video['_id']}/retry")

    assert response.status_code == 302
    assert db.videos.find_one({})["status"] == "failed"


def test_request_bodies_over_the_upload_limit_are_refused_before_parsing():
    limit = reelhost.app.config["MAX_CONTENT_LENGTH"]
    assert limit is not None
    assert limit >= reelhost.MAX_UPLOAD_MB * 1024 * 1024
