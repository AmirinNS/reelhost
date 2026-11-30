import os
import subprocess
import sys
from pathlib import Path

import fakeredis
import pytest
from pytest import MonkeyPatch
from rq import Queue

# Make the repository root importable so `modules` and `sources` resolve.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Set the testing environment before any application module is imported:
# sources.config reads these at import time.
os.environ["APP_ENV"] = "testing"
os.environ["MONGO_URI"] = os.environ.get("TEST_MONGO_URI", "mongodb://localhost:27017")
os.environ["DB_NAME"] = "reelhost_test"
os.environ.setdefault("MEDIA_ROOT", str(REPO_ROOT / "media"))
os.environ.setdefault("SIGNING_KEY", "test-signing-key-not-for-production")

import reelhost
from modules import users, videos
from reelhost import app as flask_app
from reelhost import limiter
from sources import config
from sources.config import db as config_db


@pytest.fixture
def sync_queue(monkeypatch):
    """Run jobs inline instead of handing them to a worker."""
    queue = Queue(is_async=False, connection=fakeredis.FakeStrictRedis())
    monkeypatch.setattr(reelhost, "queue", queue)
    return queue


@pytest.fixture
def db():
    """Hand out the real local test database with empty collections."""
    assert config_db.name.endswith("_test"), (
        f"Refusing to run against {config_db.name!r}: database name must end with '_test'"
    )
    for name in config_db.list_collection_names():
        if not name.startswith("system."):
            config_db[name].delete_many({})
    config_db.users.create_index("email", unique=True)
    return config_db


@pytest.fixture(scope="session", autouse=True)
def drop_test_database():
    """Drop the whole test database once the session ends."""
    yield
    config_db.client.drop_database(config_db.name)


@pytest.fixture(scope="session", autouse=True)
def isolated_media_root(tmp_path_factory):
    """Point MEDIA_ROOT at a temp directory so generated media never lands in
    the repository's gitignored media/ directory. Returns the directory."""
    root = tmp_path_factory.mktemp("media")
    patcher = MonkeyPatch()
    patcher.setattr(config, "MEDIA_ROOT", str(root))
    yield root
    patcher.undo()


@pytest.fixture
def fresh_media_root(tmp_path, monkeypatch):
    """A private MEDIA_ROOT, so a test can assert nothing was left behind."""
    root = tmp_path / "media"
    monkeypatch.setattr(config, "MEDIA_ROOT", str(root))
    return root


@pytest.fixture
def make_clip(tmp_path_factory):
    """Return a factory that writes a generated clip with ffmpeg.

    Fixtures are generated at test time and never committed.
    """
    root = tmp_path_factory.mktemp("clips")

    def make(name="clip.mp4", *, size="320x240", rate=15, duration=12, audio=True):
        path = root / name
        command = [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", f"testsrc=size={size}:rate={rate}:duration={duration}",
        ]
        if audio:
            command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"]
        else:
            command += ["-an"]
        command += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
        if audio:
            command += ["-c:a", "aac"]
        command += [str(path)]
        subprocess.run(command, check=True, capture_output=True)
        return path

    return make


@pytest.fixture
def not_a_video(tmp_path):
    """A text file renamed .mp4, the classic bad upload."""
    path = tmp_path / "broken.mp4"
    path.write_text("this is not a video\n", encoding="utf-8")
    return path


@pytest.fixture
def user_id(db):
    """A registered owner."""
    return users.create_user(db, "owner@example.com", "password123")


@pytest.fixture
def app():
    """The Flask application under test."""
    return flask_app


# A ready video's media tree, written straight to disk so delivery and page
# tests do not pay for a real encode.
MASTER_PLAYLIST = (
    "#EXTM3U\n"
    "#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360\n"
    "v360p/index.m3u8\n"
    "#EXT-X-STREAM-INF:BANDWIDTH=2400000,RESOLUTION=1280x720\n"
    "v720p/index.m3u8\n"
)
VARIANT_PLAYLIST = (
    "#EXTM3U\n"
    "#EXT-X-TARGETDURATION:6\n"
    "#EXTINF:6.000000,\n"
    "seg_00000.ts\n"
    "#EXT-X-ENDLIST\n"
)
SPRITE_VTT = (
    "WEBVTT\n"
    "\n"
    "00:00:00.000 --> 00:00:10.000\n"
    "sprite.jpg#xywh=0,0,160,90\n"
    "\n"
    "00:00:10.000 --> 00:00:20.000\n"
    "sprite.jpg#xywh=160,0,160,90\n"
)


@pytest.fixture
def ready_video(db, user_id):
    """A ready video with a media tree on disk, but no real encode."""
    video_id = videos.create_video(db, user_id, "Clip", "clip.mp4")
    videos.set_status(db, video_id, "ready", privacy="private", duration=20.0,
                      width=640, height=360, rungs=["360p", "720p"])
    directory = videos.video_dir(video_id)
    (directory / "hls" / "v360p").mkdir(parents=True)
    (directory / "hls" / "v720p").mkdir(parents=True)
    (directory / "hls" / "master.m3u8").write_text(MASTER_PLAYLIST, encoding="utf-8")
    (directory / "hls" / "v360p" / "index.m3u8").write_text(VARIANT_PLAYLIST, encoding="utf-8")
    (directory / "hls" / "v720p" / "index.m3u8").write_text(VARIANT_PLAYLIST, encoding="utf-8")
    (directory / "hls" / "v360p" / "seg_00000.ts").write_bytes(b"\x47" * 32)
    (directory / "source.mp4").write_bytes(b"the original upload")
    (directory / "poster.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    (directory / "sprite.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    (directory / "thumbs.vtt").write_text(SPRITE_VTT, encoding="utf-8")
    return videos.get_video(db, video_id)


@pytest.fixture
def owner_client(client, db, user_id):
    """A client logged in as the user the ready video belongs to."""
    client.post("/login", data={"email": "owner@example.com", "password": "password123"})
    return client


@pytest.fixture
def client(db):
    """Test client with CSRF and rate limiting switched off."""
    flask_app.config["TESTING"] = True
    flask_app.config["WTF_CSRF_ENABLED"] = False
    original_enabled = limiter.enabled
    limiter.enabled = False
    try:
        with flask_app.test_client() as test_client:
            yield test_client
    finally:
        limiter.enabled = original_enabled


@pytest.fixture
def logged_in_client(client):
    """Test client with a registered, logged-in user."""
    email = "user@example.com"
    password = "password123"
    client.post("/register", data={"email": email, "password": password})
    client.post("/login", data={"email": email, "password": password})
    return client
