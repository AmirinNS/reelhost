# Standard library
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

# Third-party
from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf import CSRFProtect
from pymongo.errors import DuplicateKeyError
from redis import Redis
from redis.exceptions import RedisError
from rq import Queue
from waitress import serve

# Local
from modules import delivery, items, jobs, signing, users, videos
from sources import config, seo
from sources.auth import User, init_login
from sources.config import (
    APP_ENV,
    DEBUG,
    IS_PRODUCTION,
    MAX_UPLOAD_MB,
    PORT,
    REDIS_URL,
    SECRET_KEY,
    SITE_URL,
    db,
)
from sources.errors import init_errors

app = Flask(__name__)
app.secret_key = SECRET_KEY
init_errors(app)   # themed error pages for every HTTP status

# CSRF protection for every POST form (login, register, and any later form).
csrf = CSRFProtect(app)

# Rate limiter — off by default, applied per-route below.
limiter = Limiter(key_func=get_remote_address, app=app)

# Harden the session and remember-me cookies.
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=IS_PRODUCTION,   # HTTPS-only in production
    REMEMBER_COOKIE_HTTPONLY=True,
    REMEMBER_COOKIE_SECURE=IS_PRODUCTION,
)

init_login(app)   # flask-login + unique index on users.email

# Refuse oversized request bodies before Werkzeug spools them to disk. The 1 MB
# slack covers the multipart headers and the title field.
app.config["MAX_CONTENT_LENGTH"] = (MAX_UPLOAD_MB + 1) * 1024 * 1024
videos.ensure_indexes(db)   # owner/created_at and privacy/status lookups

# The transcoding worker reads jobs off this Redis queue.
QUEUE_NAME = "reelhost"
queue = Queue(QUEUE_NAME, connection=Redis.from_url(REDIS_URL))

MIN_PASSWORD_LEN = 8


def _safe_next(target):
    # Prevent open redirects: only allow same-host relative paths.
    # Browsers read a backslash as a slash, so "/\evil.com" acts like "//evil.com".
    if not target or not target.startswith("/") or "\\" in target:
        return None
    parsed = urlparse(target)
    return target if not parsed.netloc and not parsed.scheme else None


@app.context_processor
def inject_globals():
    # Available in every template (footer year + baseline SEO meta).
    is_demo = current_user.is_authenticated and current_user.is_demo
    ctx = {
        "current_year": datetime.now(UTC).year,
        "max_upload_mb": config.DEMO_MAX_UPLOAD_MB if is_demo else MAX_UPLOAD_MB,
        "registration_open": config.REGISTRATION_OPEN,
        "demo_limits": {
            "videos": config.DEMO_MAX_VIDEOS,
            "mb": config.DEMO_MAX_UPLOAD_MB,
            "seconds": config.DEMO_MAX_SECONDS,
        },
    }
    ctx.update(seo.default_meta())
    return ctx


# ---------- Library, watch page and signed delivery ----------

# Signed-link expiry choices for the share dialog: (seconds, label).
LINK_CHOICES = ((3600, "1 hour"), (86400, "1 day"), (604800, "7 days"))
DEFAULT_LINK_SECONDS = 86400
# The shared demo login is public, so its links stay short-lived.
DEMO_LINK_CHOICES = LINK_CHOICES[:1]

# A watch-page token outlives the video by this much, so a viewer who leaves
# the tab open does not lose playback mid-watch.
TOKEN_BUFFER_SECONDS = 2 * 60 * 60


@app.template_filter("clock")
def clock_filter(seconds):
    """Seconds as m:ss, or h:mm:ss once past an hour."""
    total = round(seconds or 0)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


@app.template_filter("viewdate")
def viewdate_filter(value):
    """A datetime as 26 Nov 2026."""
    return value.strftime("%d %b %Y") if value else ""


@app.template_filter("moment")
def moment_filter(value):
    """A datetime as 26 Nov 2026, 14:00."""
    return value.strftime("%d %b %Y, %H:%M") if value else ""


def _viewer_id():
    """The logged-in user's id, or None for a visitor."""
    return current_user.get_id() if current_user.is_authenticated else None


def _wants_json():
    """The upload modal and the Uploads page post with XHR and want JSON back."""
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def _token_seconds(video):
    """Token lifetime for a watch page: the video's length plus a buffer."""
    return (video.get("duration") or 0) + TOKEN_BUFFER_SECONDS


def _link_choices(video_id, choices=LINK_CHOICES):
    """(seconds, label, end time, watch URL) for each signed-link expiry.

    Every URL is minted up front, so switching expiry in the share dialog is a
    client-side swap and no request is needed.
    """
    now = datetime.now(UTC)
    return [
        (
            seconds,
            label,
            now + timedelta(seconds=seconds),
            url_for("watch", video_id=video_id,
                    t=signing.sign(video_id, signing.expires_in(seconds))),
        )
        for seconds, label in choices
    ]


def _back_or_upload():
    """Return to the page a form was posted from, or the Uploads page."""
    return _safe_next(request.form.get("next")) or url_for("upload")


def _media_response(path, token, rewrite=False):
    """One media file. Playlists and the WebVTT file are rewritten so the URIs
    inside them keep the viewer authorised for segments and sprites."""
    if rewrite:
        body = delivery.rewrite_uris(path.read_text(encoding="utf-8"), token)
        response = Response(body, mimetype=delivery.mime_type(path))
    else:
        response = send_file(path, mimetype=delivery.mime_type(path), conditional=True)
    response.headers["Cache-Control"] = delivery.CACHE_CONTROL
    return response


@app.route("/videos")
@login_required
def library():
    sort = request.args.get("sort", "newest")
    if sort not in videos.SORTS:
        sort = "newest"
    return render_template(
        "library.html",
        videos=videos.list_videos(db, current_user.get_id(), sort),
        sort=sort,
    )


@app.route("/watch/<video_id>")
def watch(video_id):
    video = videos.get_video(db, video_id)
    if video is None:
        abort(404)
    viewer = _viewer_id()
    if not delivery.can_open_page(video, viewer, request.args.get("t")):
        return render_template("link_expired.html"), 403
    videos.record_view(db, video_id)
    is_owner = videos.is_owner(video, viewer)
    token = signing.sign(video_id, signing.expires_in(_token_seconds(video)))
    # The rail lists the owner's other videos, so only the owner sees it.
    rail = []
    if is_owner:
        rail = [item for item in videos.list_videos(db, viewer)
                if item["_id"] != video["_id"]][:6]
    return render_template(
        "watch.html",
        video=video,
        is_owner=is_owner,
        ready=video["status"] == "ready",
        manifest_url=url_for("serve_hls", video_id=video_id, filename="master.m3u8", t=token),
        poster_url=url_for("serve_media", video_id=video_id, filename="poster.jpg", t=token),
        vtt_url=url_for("serve_media", video_id=video_id, filename="thumbs.vtt", t=token),
        sprite_url=url_for("serve_media", video_id=video_id, filename="sprite.jpg", t=token),
        rail=rail,
        link_choices=(_link_choices(video_id, DEMO_LINK_CHOICES if current_user.is_demo else LINK_CHOICES)
                      if is_owner else []),
        default_link_seconds=DEMO_LINK_CHOICES[0][0] if is_owner and current_user.is_demo else DEFAULT_LINK_SECONDS,
    )


@app.route("/v/<video_id>/hls/<path:filename>")
def serve_hls(video_id, filename):
    """HLS playlists and segments for one video."""
    video = videos.get_video(db, video_id)
    if video is None:
        abort(404)
    token = request.args.get("t")
    if not delivery.can_watch(video, _viewer_id(), token):
        abort(403)
    path = delivery.resolve(videos.hls_dir(video_id), filename)
    if path is None or not path.is_file():
        abort(404)
    return _media_response(path, token, rewrite=path.suffix == ".m3u8")


@app.route("/v/<video_id>/media/<path:filename>")
def serve_media(video_id, filename):
    """poster.jpg, sprite.jpg and thumbs.vtt. The original upload
    (source.<ext>) is never reachable over HTTP."""
    if filename not in delivery.THUMBNAIL_FILES:
        abort(404)
    video = videos.get_video(db, video_id)
    if video is None:
        abort(404)
    token = request.args.get("t")
    if not delivery.can_watch(video, _viewer_id(), token):
        abort(403)
    path = delivery.resolve(videos.video_dir(video_id), filename)
    if path is None or not path.is_file():
        abort(404)
    return _media_response(path, token, rewrite=path.suffix == ".vtt")


@app.route("/videos/<video_id>/privacy", methods=["POST"])
@login_required
def set_video_privacy(video_id):
    _owned_video(video_id)
    # Demo uploads must never reach the public home page.
    if current_user.is_demo and request.form.get("privacy") == "public":
        abort(403)
    updated = videos.set_privacy(db, video_id, request.form.get("privacy", ""))
    if updated is None:
        message = "Choose private, unlisted or public."
        if _wants_json():
            return jsonify(ok=False, error=message), 400
        flash(message, "danger")
    elif _wants_json():
        # The share modal saves on change, so it gets the new level back
        # instead of a page reload.
        return jsonify(ok=True, privacy=updated["privacy"])
    else:
        flash(f"Privacy saved. This video is now {updated['privacy']}.", "success")
    return redirect(url_for("watch", video_id=video_id))


@app.route("/")
def index():
    recent = items.list_recent(db, limit=20)
    return render_template("index.html", items=recent)


@app.route("/health")
def health():
    return jsonify({"status": "ok", "env": APP_ENV})


@app.route("/robots.txt")
def robots_txt():
    body = "\n".join([
        "User-agent: *",
        "Allow: /",
        "Sitemap: " + SITE_URL + "/sitemap.xml",
    ]) + "\n"
    return Response(body, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap_xml():
    # Minimal static sitemap. For dynamic, DB-driven sitemaps use the add-capability skill (seo).
    urls = [SITE_URL + url_for("index")]
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{u}</loc></url>" for u in urls)
        + "</urlset>"
    )
    return Response(body, mimetype="application/xml")


@app.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def register():
    if not config.REGISTRATION_OPEN:
        abort(404)
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if not email or not password:
            flash("Email and password are required.", "danger")
            return render_template("register.html")
        if len(password) < MIN_PASSWORD_LEN:
            flash(f"Password must be at least {MIN_PASSWORD_LEN} characters.", "danger")
            return render_template("register.html")
        try:
            users.create_user(db, email, password)
        except DuplicateKeyError:
            flash("That email is already registered.", "danger")
            return render_template("register.html")
        login_user(User(users.get_by_email(db, email)))
        return redirect(url_for("index"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        doc = users.get_by_email(db, email)
        if users.verify_password(doc, password):
            login_user(User(doc))
            return redirect(_safe_next(request.args.get("next")) or url_for("index"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))


@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        return _save_upload(request.files.get("file"))
    return render_template("upload.html", **_upload_context())


def _save_upload(upload_file):
    """Stream one file to disk, queue the transcode, and answer the caller.

    A plain form gets a redirect and a flash message. The upload modal and the
    Uploads page send XHR and get JSON they can show a progress bar and a
    rejection against.
    """
    as_json = _wants_json()
    if upload_file is None or not upload_file.filename:
        return _reject_upload("Choose a video file to upload.", as_json)
    is_demo = current_user.is_demo
    max_mb = config.DEMO_MAX_UPLOAD_MB if is_demo else MAX_UPLOAD_MB
    try:
        videos.check_video_limit(
            db, current_user.get_id(), config.DEMO_MAX_VIDEOS if is_demo else None
        )
        video_id, info = videos.save_upload(
            db,
            current_user.get_id(),
            request.form.get("title", "").strip(),
            upload_file,
            max_mb * 1024 * 1024,
            max_seconds=config.DEMO_MAX_SECONDS if is_demo else None,
        )
    except videos.UploadRejected as exc:
        return _reject_upload(str(exc), as_json)
    videos.set_status(db, video_id, "queued", duration=info["duration"],
                      width=info["width"], height=info["height"])
    if as_json:
        if not _enqueue_or_fail(video_id):
            return jsonify(ok=False, error=QUEUE_DOWN_MESSAGE), 503
        return jsonify(ok=True, id=str(video_id), status="queued",
                       watch_url=url_for("watch", video_id=video_id))
    if _enqueue_or_fail(video_id):
        flash("Upload received. Transcoding runs in the background.", "success")
    return redirect(url_for("upload"))


def _reject_upload(message, as_json):
    """Refuse an upload in the shape the caller asked for."""
    if as_json:
        return jsonify(ok=False, error=message), 400
    flash(message, "danger")
    return render_template("upload.html", **_upload_context()), 400


@app.route("/videos/<video_id>/retry", methods=["POST"])
@login_required
def retry_video(video_id):
    video = _owned_video(video_id)
    if video["status"] in ("queued", "processing"):
        flash("That video is already being processed.", "warning")
        return redirect(_back_or_upload())
    videos.set_status(db, video_id, "queued")
    if _enqueue_or_fail(video_id):
        flash("Transcoding restarted.", "success")
    return redirect(_back_or_upload())


@app.route("/videos/<video_id>/delete", methods=["POST"])
@login_required
def delete_video(video_id):
    _owned_video(video_id)
    videos.delete_video(db, video_id)
    flash("Video deleted.", "success")
    return redirect(_back_or_upload())


QUEUE_DOWN_MESSAGE = "Could not reach the job queue. The upload is kept; press Retry in a moment."


def _enqueue_or_fail(video_id):
    """Queue the transcode. When Redis is down, mark the video failed so it
    does not sit in 'queued' forever, and tell the owner to retry."""
    try:
        jobs.enqueue_video(queue, video_id)
    except RedisError:
        app.logger.exception("Could not enqueue video %s", video_id)
        videos.set_status(db, video_id, "failed", error=QUEUE_DOWN_MESSAGE)
        flash(QUEUE_DOWN_MESSAGE, "warning")
        return False
    return True


def _owned_video(video_id):
    """Return the video, or 404 when it is missing or belongs to someone else."""
    video = videos.get_video(db, video_id)
    if video is None or not videos.is_owner(video, current_user.get_id()):
        abort(404)
    return video


def _upload_context():
    return {
        "videos": videos.list_videos(db, current_user.get_id()),
        "max_upload_mb": config.DEMO_MAX_UPLOAD_MB if current_user.is_demo else MAX_UPLOAD_MB,
    }


if __name__ == "__main__":
    if IS_PRODUCTION:
        # Production: proper WSGI server. The native Flask server is dev-only.
        serve(app, host="0.0.0.0", port=PORT)
    else:
        # development / testing: native Flask server with the debugger.
        app.run(host="0.0.0.0", port=PORT, debug=DEBUG)
