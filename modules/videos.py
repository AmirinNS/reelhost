"""Video documents. Pure functions over the `videos` collection."""
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from bson.errors import InvalidId
from bson.objectid import ObjectId
from werkzeug.utils import secure_filename

from modules.media_probe import InvalidMedia, probe
from sources import config
from sources.functions import utcnow

# A video moves uploaded → queued → processing → ready, or drops to failed with
# a readable message. The source file is kept either way so a failed job can be
# retried without uploading again.
DEFAULT_PRIVACY = "private"

# Who may watch: private (owner and signed links), unlisted (anyone with the
# page address, which mints a token per view), public (also listed openly).
PRIVACY_LEVELS = ("private", "unlisted", "public")

# Sort choices for the library page.
SORTS = ("newest", "views", "title")

# Read size while streaming an upload to disk.
CHUNK_BYTES = 1024 * 1024


class UploadRejected(Exception):
    """The upload is too large, has no extension, or is not a decodable video."""


def video_dir(video_id):
    """MEDIA_ROOT/<id>/, holding the source, the HLS output and the thumbnails."""
    return Path(config.MEDIA_ROOT) / str(video_id)


def hls_dir(video_id):
    return video_dir(video_id) / "hls"


def source_ext(filename):
    """Lower-cased suffix including the dot, or '' when there is none."""
    return Path(secure_filename(filename or "")).suffix.lower()


def source_path(video_id, ext):
    return video_dir(video_id) / f"source{ext}"


def ensure_indexes(db):
    db.videos.create_index([("owner_id", 1), ("created_at", -1)])
    db.videos.create_index([("privacy", 1), ("status", 1)])


def normalize_tags(value):
    """Up to five unique lower-case tags, each at most 24 characters."""
    if not isinstance(value, (list, tuple)):
        return []
    result = []
    for tag in value:
        cleaned = str(tag).strip().lower()[:24]
        if cleaned and cleaned not in result:
            result.append(cleaned)
        if len(result) == 5:
            break
    return result


def normalize_http_url(value):
    """Only web links may be rendered as a viewer's licence/source link."""
    raw = (value or "").strip()
    try:
        parsed = urlsplit(raw)
        valid = parsed.scheme in ("http", "https") and parsed.hostname
    except ValueError:
        valid = False
    return raw if valid else ""


def set_details(db, video_id, title, description="", tags=None, credit="",
                license="", license_url=""):
    """Replace an owner-editable video's metadata."""
    fields = {
        "title": (title or "").strip()[:200],
        "description": (description or "").strip(),
        "tags": normalize_tags(tags),
        "credit": (credit or "").strip()[:200],
        "license": (license or "").strip()[:200],
        "license_url": normalize_http_url(license_url),
    }
    db.videos.update_one({"_id": _object_id(video_id)}, {"$set": fields})
    return get_video(db, video_id)


def create_video(db, owner_id, title, filename):
    doc = {
        "owner_id": _object_id(owner_id),
        "title": title,
        "source_name": filename,
        "source_ext": source_ext(filename),
        "privacy": DEFAULT_PRIVACY,
        "status": "uploaded",
        "error": "",
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "rungs": [],
        "embed_domains": [],
        "views": 0,
        "description": "",
        "tags": [],
        "credit": "",
        "license": "",
        "license_url": "",
        "created_at": utcnow(),
    }
    return db.videos.insert_one(doc).inserted_id


def set_status(db, video_id, status, **fields):
    """Set the status plus any extra fields; returns the updated document."""
    if "tags" in fields:
        fields["tags"] = normalize_tags(fields["tags"])
    if status == "failed":
        fields.setdefault("error", "Unknown error")
    else:
        fields.setdefault("error", "")
    if status == "ready":
        fields["ready_at"] = utcnow()
    fields["status"] = status
    db.videos.update_one({"_id": _object_id(video_id)}, {"$set": fields})
    return get_video(db, video_id)


def list_videos(db, owner_id, sort="newest"):
    """The owner's videos: newest first, most viewed, or by title.

    "newest" is sorted in MongoDB so `_id` breaks ties between uploads that
    land in the same millisecond. The other two sort in Python from a
    newest-first list, so a stable sort keeps that order inside each group.
    """
    query = {"owner_id": _object_id(owner_id)}
    if sort == "newest":
        return list(db.videos.find(query).sort([("created_at", -1), ("_id", -1)]))
    found = list(db.videos.find(query).sort([("created_at", -1), ("_id", -1)]))
    if sort == "views":
        found.sort(key=lambda v: v.get("views", 0), reverse=True)
    elif sort == "title":
        found.sort(key=lambda v: v.get("title", "").lower())
    return found


def get_video(db, video_id):
    try:
        object_id = _object_id(video_id)
    except InvalidId:
        return None
    return db.videos.find_one({"_id": object_id})


def is_owner(video, user_id):
    """True when the document belongs to this user. Ids compare as strings so
    a session id (a string) matches a stored ObjectId."""
    return str(video.get("owner_id")) == str(user_id)


def set_privacy(db, video_id, privacy):
    """Change who may watch. Returns the updated document, or None when the
    privacy level is not one reelhost knows."""
    if privacy not in PRIVACY_LEVELS:
        return None
    db.videos.update_one({"_id": _object_id(video_id)}, {"$set": {"privacy": privacy}})
    return get_video(db, video_id)


def normalize_embed_domain(value):
    """A CSP host source: hostname or hostname:port, with no scheme or path.

    Bare hosts work over HTTP and HTTPS. IDNA keeps Unicode domains usable,
    and urlsplit's port check rejects values outside 1 to 65535.
    """
    raw = (value or "").strip().lower()
    if not raw or len(raw) > 253 or any(char in raw for char in " \t\r\n/\\?#@*;'\""):
        raise ValueError("Enter a site such as learn.example.com or localhost:5075.")
    try:
        parsed = urlsplit("//" + raw)
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Enter a valid site and port, such as localhost:5075.") from exc
    if not host or parsed.username is not None or parsed.password is not None or parsed.path:
        raise ValueError("Enter a site such as learn.example.com or localhost:5075.")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("Enter a valid site name.") from exc
    if ":" in host:
        host = f"[{host}]"
    return f"{host}:{port}" if port is not None else host


def set_embed_domains(db, video_id, domains):
    """Replace a video's normalised allowed-site list."""
    normalized = list(dict.fromkeys(normalize_embed_domain(domain) for domain in domains))
    db.videos.update_one({"_id": _object_id(video_id)}, {"$set": {"embed_domains": normalized}})
    return get_video(db, video_id)


def change_embed_domain(db, video_id, domain, remove=False):
    """Add or remove one allowed site. Returns the updated document."""
    normalized = normalize_embed_domain(domain)
    operation = "$pull" if remove else "$addToSet"
    db.videos.update_one({"_id": _object_id(video_id)}, {operation: {"embed_domains": normalized}})
    return get_video(db, video_id)


def record_view(db, video_id):
    """Count one watch-page view."""
    db.videos.update_one({"_id": _object_id(video_id)}, {"$inc": {"views": 1}})


def delete_video(db, video_id):
    """Remove the document and MEDIA_ROOT/<id>/. True when one was removed."""
    video = get_video(db, video_id)
    if video is None:
        return False
    db.videos.delete_one({"_id": video["_id"]})
    shutil.rmtree(video_dir(video["_id"]), ignore_errors=True)
    return True


def check_video_limit(db, owner_id, maximum):
    """Refuse an upload when the owner already has `maximum` videos."""
    if maximum is not None and db.videos.count_documents({"owner_id": _object_id(owner_id)}) >= maximum:
        raise UploadRejected(
            f"This demo account already has {maximum} videos. Delete one before uploading another."
        )


def save_upload(db, owner_id, title, file_storage, max_bytes, max_seconds=None, tags=None):
    """Create the video, stream the upload to disk, then probe it.

    Returns (video_id, probe result). Raises UploadRejected and leaves nothing
    on disk or in the database when the file is too large, has no extension or
    is not a decodable video.
    """
    source_name = secure_filename(file_storage.filename or "")
    ext = source_ext(source_name)
    if not ext:
        raise UploadRejected("That file has no extension, so its format is unknown.")
    if file_storage.content_length and file_storage.content_length > max_bytes:
        raise UploadRejected(_too_large_message(max_bytes))

    video_id = create_video(db, owner_id, title or source_name, source_name)
    directory = video_dir(video_id)
    destination = directory / f"source{ext}"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        _stream_to_disk(file_storage, destination, max_bytes)
        info = probe(destination)
        if max_seconds is not None and info["duration"] > max_seconds:
            raise UploadRejected(
                f"Demo videos must be {max_seconds} seconds or shorter. Choose a shorter clip."
            )
    except InvalidMedia as exc:
        delete_video(db, video_id)
        # The probe error names internal paths, so it stays out of the message.
        raise UploadRejected(
            "That file is not a video reelhost can read. Choose an MP4, MOV, MKV or WebM file."
        ) from exc
    except Exception:
        delete_video(db, video_id)
        raise
    set_details(db, video_id, title or source_name, tags=tags)
    return video_id, info


def _stream_to_disk(file_storage, destination, max_bytes):
    """Copy the upload in chunks, stopping as soon as it passes `max_bytes`."""
    written = 0
    with open(destination, "wb") as handle:
        while chunk := file_storage.stream.read(CHUNK_BYTES):
            written += len(chunk)
            if written > max_bytes:
                raise UploadRejected(_too_large_message(max_bytes))
            handle.write(chunk)


def _too_large_message(max_bytes):
    return f"Videos must be {max_bytes // (1024 * 1024)} MB or smaller."


def _object_id(value):
    return value if isinstance(value, ObjectId) else ObjectId(str(value))
