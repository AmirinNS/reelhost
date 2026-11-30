"""Video documents: create, the status flow, list, get, delete, ownership."""

from modules import videos


def _create(db, owner_id, title="Clip"):
    return videos.create_video(db, owner_id, title, "clip.mp4")


def test_create_video_defaults(db, user_id):
    video = videos.get_video(db, _create(db, user_id))
    assert video["status"] == "uploaded"
    assert video["privacy"] == "private"
    assert video["title"] == "Clip"
    assert video["source_name"] == "clip.mp4"
    assert video["source_ext"] == ".mp4"
    assert video["rungs"] == []
    assert video["views"] == 0


def test_create_video_stores_the_owner_as_an_object_id(db, user_id):
    video = videos.get_video(db, _create(db, user_id))
    assert video["owner_id"] == user_id


def test_set_status_records_extra_fields(db, user_id):
    video_id = _create(db, user_id)
    videos.set_status(db, video_id, "ready", duration=12.5, width=320, height=240,
                      rungs=["360p"])
    video = videos.get_video(db, video_id)
    assert video["status"] == "ready"
    assert video["duration"] == 12.5
    assert video["rungs"] == ["360p"]
    assert video["ready_at"] is not None


def test_a_failed_status_keeps_the_error_message(db, user_id):
    video_id = _create(db, user_id)
    videos.set_status(db, video_id, "failed", error="ffmpeg: moov atom not found")
    assert videos.get_video(db, video_id)["error"] == "ffmpeg: moov atom not found"


def test_a_failed_status_without_a_message_gets_a_default(db, user_id):
    video_id = _create(db, user_id)
    videos.set_status(db, video_id, "failed")
    assert videos.get_video(db, video_id)["error"] == "Unknown error"


def test_recovering_clears_the_previous_error(db, user_id):
    video_id = _create(db, user_id)
    videos.set_status(db, video_id, "failed", error="boom")
    videos.set_status(db, video_id, "ready")
    assert videos.get_video(db, video_id)["error"] == ""


def test_list_videos_returns_only_this_owner_newest_first(db, user_id):
    other = _other_owner(db)
    videos.create_video(db, other, "Theirs", "clip.mp4")
    videos.create_video(db, user_id, "First", "clip.mp4")
    videos.create_video(db, user_id, "Second", "clip.mp4")

    titles = [video["title"] for video in videos.list_videos(db, user_id)]
    assert titles == ["Second", "First"]


def test_list_videos_accepts_a_string_owner_id(db, user_id):
    videos.create_video(db, user_id, "Clip", "clip.mp4")
    assert len(videos.list_videos(db, str(user_id))) == 1


def test_get_video_returns_none_for_an_unknown_id(db):
    assert videos.get_video(db, "507f1f77bcf86cd799439011") is None


def test_get_video_returns_none_for_a_malformed_id(db):
    assert videos.get_video(db, "not-an-id") is None


def test_is_owner_compares_ids_as_strings(db, user_id):
    video = videos.get_video(db, _create(db, user_id))
    assert videos.is_owner(video, str(user_id)) is True
    assert videos.is_owner(video, user_id) is True
    assert videos.is_owner(video, "507f1f77bcf86cd799439011") is False


def test_delete_video_removes_the_document_and_the_directory(db, user_id):
    video_id = _create(db, user_id)
    directory = videos.video_dir(video_id)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "source.mp4").write_bytes(b"x")

    assert videos.delete_video(db, video_id) is True
    assert videos.get_video(db, video_id) is None
    assert not directory.exists()


def test_delete_video_on_an_unknown_id_returns_false(db):
    assert videos.delete_video(db, "507f1f77bcf86cd799439011") is False


def test_ensure_indexes_creates_the_documented_indexes(db):
    videos.ensure_indexes(db)
    fields = [tuple(index["key"]) for index in db.videos.list_indexes()]
    assert ("owner_id", "created_at") in fields
    assert ("privacy", "status") in fields


def test_source_ext_normalises_the_suffix():
    assert videos.source_ext("My Holiday.MP4") == ".mp4"
    assert videos.source_ext("clip.mov") == ".mov"
    assert videos.source_ext("noextension") == ""
    assert videos.source_ext("../../etc/passwd") == ""


def test_paths_follow_the_documented_layout(db, user_id):
    video_id = _create(db, user_id)
    assert videos.video_dir(video_id).name == str(video_id)
    assert videos.hls_dir(video_id).parent == videos.video_dir(video_id)
    assert videos.source_path(video_id, ".mp4").name == "source.mp4"


def _other_owner(db):
    from modules import users

    return users.create_user(db, "other@example.com", "password123")
