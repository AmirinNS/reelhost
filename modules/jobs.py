"""The RQ transcoding job."""
import math

from rq.callbacks import Callback

from modules import ladder, thumbnails, transcode, videos
from modules.media_probe import probe
from sources import config

# A floor so short clips still get a sane ceiling, plus a per-second allowance
# for the three-rung encode at preset medium.
MIN_JOB_TIMEOUT = 300
SECONDS_PER_SOURCE_SECOND = 10
TIMEOUT_SLACK = 60

# A video already in one of these states must not be overwritten by a failure
# callback that arrives late.
DONE_STATUSES = ("ready", "failed")

# RQ raises these without a message of their own when the work-horse dies, so
# the type name is all there is to show the owner.
WORKER_DEATH_TYPES = {
    "AbandonedJobError": "the transcoding worker stopped before the job finished",
}


def job_timeout_for(duration):
    """Job timeout in seconds, scaled by the source duration."""
    per_second = math.ceil(duration * SECONDS_PER_SOURCE_SECOND)
    return max(MIN_JOB_TIMEOUT, per_second + TIMEOUT_SLACK)


def process_video(video_id, db=None):
    """RQ job: probe, encode the ladder, write thumbnails, then mark ready.

    Any exception marks the video failed with a readable message and keeps the
    source on disk, so the job can be retried without another upload.
    """
    db = config.db if db is None else db
    video = videos.get_video(db, video_id)
    if video is None:
        return None

    videos.set_status(db, video_id, "processing")
    try:
        source = videos.source_path(video_id, video["source_ext"])
        hls_dir = videos.hls_dir(video_id)
        hls_dir.mkdir(parents=True, exist_ok=True)
        info = probe(source)
        rungs = ladder.ladder_for(info["height"])
        transcode.run_transcode(source, hls_dir, rungs, info["has_audio"])
        thumbnails.make_thumbnails(
            source, videos.video_dir(video_id),
            info["duration"], info["width"], info["height"],
        )
    except Exception as exc:
        videos.set_status(db, video_id, "failed", error=str(exc) or type(exc).__name__)
        raise

    videos.set_status(
        db, video_id, "ready",
        duration=info["duration"],
        width=info["width"],
        height=info["height"],
        rungs=[rung["name"] for rung in rungs],
    )
    return video_id


def enqueue_video(queue, video_id):
    """Queue process_video with a timeout sized from the video's duration."""
    video = videos.get_video(config.db, video_id)
    duration = (video or {}).get("duration") or 0
    return queue.enqueue(
        process_video,
        video_id,
        job_timeout=job_timeout_for(duration),
        on_failure=Callback(mark_video_failed),
    )


def mark_video_failed(job, connection, exc_type, exc_value, traceback):
    """RQ failure callback.

    A job killed mid-transcode never reaches its own except block, so without
    this the video would stay 'processing' forever. Only fills in a message
    when process_video did not already record one.
    """
    video_id = job.args[0] if job.args else None
    if video_id is None:
        return
    video = videos.get_video(config.db, video_id)
    if video is None or video.get("status") in DONE_STATUSES:
        return
    message = str(exc_value).strip() if exc_value else ""
    if not message:
        name = getattr(exc_type, "__name__", "")
        message = WORKER_DEATH_TYPES.get(name, name or "the transcoding job failed")
    videos.set_status(config.db, video_id, "failed", error=f"Job stopped early: {message}")
