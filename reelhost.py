# Standard library
from datetime import UTC, datetime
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
from modules import items, jobs, users, videos
from sources import seo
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
    ctx = {"current_year": datetime.now(UTC).year}
    ctx.update(seo.default_meta())
    return ctx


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
        upload_file = request.files.get("file")
        if upload_file is None or not upload_file.filename:
            flash("Choose a video file to upload.", "danger")
            return render_template("upload.html", **_upload_context()), 400
        try:
            video_id, info = videos.save_upload(
                db,
                current_user.get_id(),
                request.form.get("title", "").strip(),
                upload_file,
                MAX_UPLOAD_MB * 1024 * 1024,
            )
        except videos.UploadRejected as exc:
            flash(str(exc), "danger")
            return render_template("upload.html", **_upload_context()), 400
        videos.set_status(db, video_id, "queued", duration=info["duration"],
                          width=info["width"], height=info["height"])
        if _enqueue_or_fail(video_id):
            flash("Upload received. Transcoding runs in the background.", "success")
        return redirect(url_for("upload"))
    return render_template("upload.html", **_upload_context())


@app.route("/videos/<video_id>/retry", methods=["POST"])
@login_required
def retry_video(video_id):
    video = _owned_video(video_id)
    if video["status"] in ("queued", "processing"):
        flash("That video is already being processed.", "warning")
        return redirect(url_for("upload"))
    videos.set_status(db, video_id, "queued")
    if _enqueue_or_fail(video_id):
        flash("Transcoding restarted.", "success")
    return redirect(url_for("upload"))


@app.route("/videos/<video_id>/delete", methods=["POST"])
@login_required
def delete_video(video_id):
    _owned_video(video_id)
    videos.delete_video(db, video_id)
    flash("Video deleted.", "success")
    return redirect(url_for("upload"))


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
        "max_upload_mb": MAX_UPLOAD_MB,
    }


if __name__ == "__main__":
    if IS_PRODUCTION:
        # Production: proper WSGI server. The native Flask server is dev-only.
        serve(app, host="0.0.0.0", port=PORT)
    else:
        # development / testing: native Flask server with the debugger.
        app.run(host="0.0.0.0", port=PORT, debug=DEBUG)
