"""The RQ job: a good clip reaches ready, a bad one fails but keeps its source."""

import shutil
from types import SimpleNamespace

import fakeredis
import pytest
from rq import Queue
from rq.exceptions import AbandonedJobError

from modules import jobs, videos


@pytest.fixture
def sync_queue():
    """A queue that runs each job inline instead of handing it to a worker."""
    return Queue(is_async=False, connection=fakeredis.FakeStrictRedis())


def _place(db, owner_id, clip, name="clip.mp4"):
    """Create a video with `clip` already written to its source path."""
    video_id = videos.create_video(db, owner_id, "Clip", name)
    videos.video_dir(video_id).mkdir(parents=True, exist_ok=True)
    shutil.copy(clip, videos.source_path(video_id, ".mp4"))
    return video_id


def test_the_job_reaches_ready_and_writes_the_ladder(db, user_id, make_clip, sync_queue):
    video_id = _place(db, user_id, make_clip(duration=6, size="640x480"))

    jobs.enqueue_video(sync_queue, video_id)

    video = videos.get_video(db, video_id)
    assert video["status"] == "ready"
    assert video["rungs"] == ["360p", "480p"]
    assert video["duration"] == pytest.approx(6.0, abs=0.2)
    assert (video["width"], video["height"]) == (640, 480)
    assert video["ready_at"] is not None

    hls = videos.hls_dir(video_id)
    master = (hls / "master.m3u8").read_text(encoding="utf-8")
    assert "v360p/index.m3u8" in master
    assert "v480p/index.m3u8" in master
    assert master.count("#EXT-X-STREAM-INF") == 2
    for rung in video["rungs"]:
        assert list((hls / f"v{rung}").glob("seg_*.ts"))
        playlist = (hls / f"v{rung}" / "index.m3u8").read_text(encoding="utf-8")
        assert "#EXT-X-ENDLIST" in playlist
        assert "#EXT-X-PLAYLIST-TYPE:VOD" in playlist

    directory = videos.video_dir(video_id)
    assert (directory / "poster.jpg").exists()
    assert (directory / "sprite.jpg").exists()
    assert (directory / "thumbs.vtt").exists()


def test_a_video_without_audio_transcodes(db, user_id, make_clip, sync_queue):
    video_id = _place(db, user_id, make_clip("silent.mp4", duration=4, audio=False))

    jobs.enqueue_video(sync_queue, video_id)

    video = videos.get_video(db, video_id)
    assert video["status"] == "ready"
    master = (videos.hls_dir(video_id) / "master.m3u8").read_text(encoding="utf-8")
    assert "mp4a" not in master


def test_a_failed_job_records_the_error_and_keeps_the_source(
    db, user_id, not_a_video, sync_queue
):
    video_id = _place(db, user_id, not_a_video, "broken.mp4")

    jobs.enqueue_video(sync_queue, video_id)

    video = videos.get_video(db, video_id)
    assert video["status"] == "failed"
    assert video["error"]
    assert videos.source_path(video_id, ".mp4").exists()


def test_a_failed_job_can_be_retried(db, user_id, make_clip, not_a_video, sync_queue):
    video_id = _place(db, user_id, not_a_video, "broken.mp4")
    jobs.enqueue_video(sync_queue, video_id)
    assert videos.get_video(db, video_id)["status"] == "failed"

    shutil.copy(make_clip(duration=4), videos.source_path(video_id, ".mp4"))
    jobs.enqueue_video(sync_queue, video_id)

    assert videos.get_video(db, video_id)["status"] == "ready"


def test_process_video_on_an_unknown_id_is_a_no_op(db, sync_queue):
    assert jobs.process_video("507f1f77bcf86cd799439011", db=db) is None
    assert db.videos.count_documents({}) == 0


def test_the_job_timeout_grows_with_duration():
    assert jobs.job_timeout_for(0) == jobs.job_timeout_for(1)
    assert jobs.job_timeout_for(600) > jobs.job_timeout_for(60)


def test_an_abandoned_job_ends_failed_with_a_readable_message(db, user_id, sync_queue):
    """RQ hands this callback the job a dead worker left behind, so without it
    the video would stay 'processing' forever."""
    video_id = videos.create_video(db, user_id, "Clip", "clip.mp4")
    videos.set_status(db, video_id, "processing")

    jobs.mark_video_failed(
        SimpleNamespace(args=[str(video_id)]), None,
        AbandonedJobError, AbandonedJobError(), None,
    )

    video = videos.get_video(db, video_id)
    assert video["status"] == "failed"
    assert "stopped early" in video["error"]
    assert "worker" in video["error"]


def test_a_late_failure_callback_does_not_overwrite_a_finished_video(
    db, user_id, make_clip, sync_queue
):
    video_id = _place(db, user_id, make_clip(duration=4))
    jobs.enqueue_video(sync_queue, video_id)
    assert videos.get_video(db, video_id)["status"] == "ready"

    jobs.mark_video_failed(
        SimpleNamespace(args=[str(video_id)]), None,
        AbandonedJobError, AbandonedJobError(), None,
    )

    assert videos.get_video(db, video_id)["status"] == "ready"
