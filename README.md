# reelhost

Self-hosted video host. A user uploads a video, a background worker turns it
into multi-quality HLS with a poster and scrub thumbnails, and the owner shares
it through expiring signed links or an embed on allowed sites. A later
e-learning repo uses reelhost as its video backend through a small JSON API.

Phases A to D of the plan are built. Phase A covers the Flask baseline, email
and password accounts, and the infrastructure (Redis, RQ, Docker Compose, CI).
Phase B adds the upload pipeline: uploads are checked with ffprobe, then a
background worker builds an HLS ladder (360p, 720p and 1080p, skipping rungs
above the source), a poster, and a scrub-preview sprite with a WebVTT index.
Failed jobs keep the source and can be retried. Phase C adds playback and
sharing: a video library with grid and list views, a watch page with an hls.js
player (quality menu, scrub previews, keyboard controls), private, unlisted and
public videos, and expiring HMAC-signed links that travel into every playlist
and thumbnail URL. Phase C2 adds a shared demo login with tight limits (3
videos, 20 MB and 60 seconds each, no public videos, one-hour links) and a
nightly reset script, plus a `REGISTRATION_OPEN` setting that closes sign-up.
Phase D adds embeds (an iframe player that only allowed sites can frame,
enforced with CSP frame-ancestors), per-user API keys stored as SHA-256 hashes,
and a Bearer-authenticated JSON API under `/api/v1` that lists videos and
mints signed playlist and embed links for up to seven days. The public
showcase is planned, not built. The design system is in `DESIGN.md`.

## Stack

- Flask (Python), thin routes over a functional service layer
- MongoDB through PyMongo, no ORM
- Bootstrap 5 (CDN), Jinja2 templates, vanilla JS
- RQ and Redis for background transcoding
- waitress in production, the native Flask server in development and testing

## Local setup with uv

ffmpeg and ffprobe are needed by the transcoding worker and by the test suite,
which generates its video fixtures with ffmpeg at test time.

```bash
# 1. Sync dependencies
uv sync

# 2. Configure the environment
cp .env.example .env   # then edit the values

# 3. Start MongoDB and Redis locally, then run
uv run python reelhost.py
# http://localhost:5000
```

Redis is not required to boot the web process yet. The worker needs it.

## Configuration

Every setting lives in `.env`. Copy `.env.example` and edit it.

| Setting | Default | Notes |
|---------|---------|-------|
| `APP_ENV` | `development` | `development`, `testing` or `production`. Production uses waitress and turns debug off. |
| `MONGO_URI` | `mongodb://localhost:27017` | The app and MongoDB are assumed to be co-located. |
| `DB_NAME` | `reelhost` | Database name. |
| `SECRET_KEY` | `dev-secret-change-me` | Signs session cookies and CSRF tokens. Set a strong random value in production. |
| `PORT` | `5000` | Port the server listens on. |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection for RQ jobs. |
| `MEDIA_ROOT` | `./media` | One directory per video holds the source upload, HLS output, poster, sprite sheet and VTT file. Never commit it. |
| `MAX_UPLOAD_MB` | `2048` | Largest source upload accepted, in megabytes. |
| `SIGNING_KEY` | empty | HMAC key for expiring signed playback links. Required when `APP_ENV=production`, and it must differ from `SECRET_KEY`. |
| `SITE_NAME` | `reelhost` | Site name used in meta tags. |
| `SITE_URL` | `http://localhost:5000` | Base URL used for canonical links, robots.txt and sitemap.xml. |

`MEDIA_ROOT` is gitignored. Nothing writes there yet.

## Running tests

```bash
uv run pytest
```

The suite talks to a real MongoDB, so a local `mongod` must be running on
`mongodb://localhost:27017`. Tests use the database `reelhost_test`, which is
emptied before each test and dropped at the end of the session. Redis is not
needed for the current tests.

`uv run ruff check .` lints the repository.

## Docker Compose

```bash
docker compose up --build
```

This starts four services that share a `media` volume.

| Service | Image or command | Purpose |
|---------|------------------|---------|
| `mongo` | `mongo:7` | Database, with a healthcheck the other services wait on. |
| `redis` | `redis:7-alpine` | Job queue for RQ. |
| `web` | `uv run python reelhost.py` | waitress server on port 5000, `APP_ENV=production`. |
| `worker` | `uv run rq worker reelhost` | Consumes the `reelhost` queue. ffmpeg is installed in the image. |

On macOS, port 5000 is taken by Control Center, so run the stack on another
host port.

```bash
PORT=5001 docker compose up --build
# http://localhost:5001
```

Compose supplies fallback values for `SECRET_KEY` and `SIGNING_KEY` so the
stack boots out of the box. Override both with real random values before
exposing it to a network.

Bring the stack down with `docker compose down -v`.

## Layout

- `reelhost.py` Flask entrypoint, routes only
- `modules/` business logic, pure functions that take `db` explicitly
- `sources/` config and shared helpers
- `templates/` Jinja2 templates, `base.html` plus `_navbar.html`, `_footer.html` and `_flash.html` partials
- `static/` CSS, JS and images
- `tests/` pytest suite
- `plans/` feature plans in kebab-case markdown

## What is tested now

`tests/test_auth.py` covers register, login, logout, duplicate email, short
passwords, the open-redirect guard on `next`, CSRF rejection, rate limiting and
navbar state. `tests/test_clean_room.py` scans every tracked file for a hashed
denylist of employer names, home paths and email addresses, and includes a
self-test that proves the scanner flags them.

## CI

`.github/workflows/ci.yml` syncs dependencies with uv, installs ffmpeg, starts
Mongo and Redis as services, and runs `uv run pytest`.
