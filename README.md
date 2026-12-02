<img src="static/img/logo.svg" alt="reelhost" width="164" height="40">

# reelhost

Self-hosted video hosting with multi-quality HLS, thumbnails, signed links,
restricted embeds and a small JSON API. Anonymous visitors can browse the
public showcase, search titles and tags, watch videos and open creator channels.
Owners get a library, upload tools, privacy controls and video management.

Live site: https://reelhost.amirinns.site

Source: https://github.com/AmirinNS/reelhost

## Features

- Uploads checked with ffprobe, then transcoded in a background worker
- H.264/AAC HLS ladder at 360p, 720p and 1080p, skipping rungs above the source
- Poster, sprite sheet and WebVTT scrub previews
- hls.js player with quality switching, keyboard seeking and native Safari HLS
- Private, unlisted and public videos
- HMAC-SHA256 signed links that expire, with tokens carried into every playlist
- Iframe embeds restricted with CSP `frame-ancestors`
- Public home, MongoDB text search, tag filters and channel pages
- API keys stored only as SHA-256 hashes, plus a Bearer-authenticated JSON API
- Shared demo login with upload limits and a nightly reset script

## Architecture

```text
Browser / e-learning app
          |
          | HTTPS
          v
Cloudflare Tunnel
          |
          v
+---------web---------+       +--------worker--------+
| Flask / waitress    |       | RQ worker            |
| pages + JSON API    |       | ffprobe, ffmpeg      |
+---+-----------+-----+       +----+------------+----+
    |           |                  |            |
    |           +---- Redis queue -+            |
    v                                            v
+--------- MongoDB --------+             +------media------+
| users, videos, API keys  |             | source, HLS,    |
+--------------------------+             | poster, sprite  |
                                         +-----------------+
```

The web and worker share MongoDB and the `MEDIA_ROOT` volume. Redis carries
transcoding jobs. Cloudflare Tunnel exposes the web service without opening an
inbound port on the host. Media stays on local disk in v1.

## Stack

- Flask, Jinja2, Bootstrap 5 and vanilla JavaScript
- MongoDB through PyMongo, with no ORM
- RQ and Redis for background transcoding
- ffmpeg and ffprobe for probing, encoding and thumbnails
- waitress in production
- Docker Compose for the full stack
- pytest with a real MongoDB test database

The approved interface tokens and layouts are documented in `DESIGN.md` and
`design/reelhost-v1/DECISIONS.md`.

## Quick start with Docker Compose

Install Docker with Compose, then run from the repository root.

```bash
cp .env.example .env
# Set SECRET_KEY, SIGNING_KEY and SITE_URL in .env before exposing the site.
docker compose up --build
```

Open http://localhost:5000. On macOS, port 5000 is used by Control Center. Run
on another host port instead.

```bash
PORT=5001 docker compose up --build
# http://localhost:5001
```

Compose starts MongoDB, Redis, the web server and the transcoding worker. They
share the `media` volume. Stop the stack with `docker compose down`. Add `-v`
only when you intend to delete the database and all uploaded media.

### Configuration

| Setting | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | `development`, `testing` or `production`. Production uses waitress with debug off. |
| `MONGO_URI` | `mongodb://localhost:27017` | MongoDB connection URI. |
| `DB_NAME` | `reelhost` | MongoDB database name. |
| `SECRET_KEY` | `dev-secret-change-me` | Session and CSRF signing. Set a strong random value in production. |
| `SIGNING_KEY` | empty | HMAC key for signed playback links. Required in production and must differ from `SECRET_KEY`. |
| `PORT` | `5000` | Server port. Compose publishes it as the host port. |
| `REDIS_URL` | `redis://localhost:6379/0` | RQ Redis connection. |
| `MEDIA_ROOT` | `./media` | Source uploads, HLS output, posters, sprites and VTT files. Gitignored. |
| `MAX_UPLOAD_MB` | `2048` | Web upload size limit. |
| `SITE_URL` | `http://localhost:5000` | Public base URL used in metadata and API links. |
| `REGISTRATION_OPEN` | `true` | Set to `false` for the private launch with a shared demo login. |
| `DEMO_MAX_VIDEOS` | `3` | Maximum videos on a demo account. |
| `DEMO_MAX_UPLOAD_MB` | `20` | Per-file demo upload limit. |
| `DEMO_MAX_SECONDS` | `60` | Maximum probed demo video duration. |

Never commit `.env`, `media/` or generated HLS output. Back up MongoDB and
`MEDIA_ROOT` together. Deleting both a video document and its
`MEDIA_ROOT/<video id>/` directory removes the video completely.

## Local development with uv

Use the project virtualenv through uv. Install ffmpeg and ffprobe first.

```bash
uv sync
cp .env.example .env
# Start a local MongoDB, then:
uv run python reelhost.py
```

Redis is required for uploads and the worker. Start the worker separately when
running the web process outside Compose.

```bash
uv run rq worker reelhost
```

### Demo account

```bash
uv run python scripts/create_demo_user.py --email demo@example.com --channel-name "Demo Channel"
```

The script prompts for the password without echoing it. Demo users cannot
publish videos, open API key pages or mint links longer than one hour.
`scripts/reset_demo.py` deletes demo-owned videos and their media directories,
without touching other accounts.

### Seed the public showcase

`scripts/demo_videos.json` ships empty. Fill it with verified HTTPS download
URLs, local files, or both across different entries, then run on the server.

```bash
uv run python scripts/seed_demo.py \
  --manifest scripts/demo_videos.json \
  --owner-email showcase@example.com \
  --channel-name "Showcase"
```

Each entry requires `title` and exactly one of `url` or `file`. Optional fields
are `description`, `tags`, `credit`, `license` and `license_url`. Remote URLs
must use HTTPS. Seeded videos are public and owned by a normal, non-demo
account with no usable password. Existing entries are skipped by URL or by the
local file's SHA-256 hash. Seeding uses the normal transcode job and runs from
the server shell, outside the web upload limit.

Asset credits belong in `docs/assets.md`.

## JSON API

Create a key under **Account menu > API keys**. It is shown once. Send it as a
Bearer token.

```bash
curl -H "Authorization: Bearer $REELHOST_API_KEY" \
  https://reelhost.amirinns.site/api/v1/videos

curl -H "Authorization: Bearer $REELHOST_API_KEY" \
  https://reelhost.amirinns.site/api/v1/videos/VIDEO_ID
```

Mint a signed playlist URL and embed URL with an expiry between 1 and 604800
seconds (7 days). Ready videos only.

```bash
curl -X POST \
  -H "Authorization: Bearer $REELHOST_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"expires_in":86400}' \
  https://reelhost.amirinns.site/api/v1/videos/VIDEO_ID/links
```

Keys are owner-scoped and revocable. Demo accounts cannot use the API. API
responses use the scaffold's JSON errors for invalid requests.

### Mint a key on the server

For an existing non-demo account, including showcase accounts with no usable
password, run this on the server. The command prints only the raw key on stdout
and writes a one-time notice to stderr. Store the key when it appears.

```bash
sudo -u reelhost .venv/bin/python scripts/create_api_key.py --email <account> --label coursedeck
```

Demo accounts cannot have API keys.

## Security notes

- Signed links use HMAC-SHA256 with `compare_digest`. Private media requires the
  owner session or an unexpired token. Playlists and WebVTT files propagate the
  token to their child resources.
- HLS paths use `safe_join`. The thumbnail route serves only `poster.jpg`,
  `sprite.jpg` and `thumbs.vtt`. Original `source.*` uploads are never served.
- Every page defaults to `frame-ancestors 'self'`. `/embed/<id>` instead sets
  the owner's allowed-site list, or `frame-ancestors 'none'` when it is empty.
- Uploads are size-limited while streaming, probed before queueing, and checked
  again by the worker. Forms use CSRF tokens. Auth routes are rate-limited.
- Demo accounts have video-count, size and duration limits, capped link
  lifetimes and no public publishing or API access.
- Keep `SECRET_KEY` and `SIGNING_KEY` private and use different strong random
  values. Terminate HTTPS through the tunnel or another TLS reverse proxy.
- The Compose fallback secrets are for local evaluation only. Replace them
  before exposing reelhost to a network.

## Tests and CI

The suite uses a real local MongoDB at `mongodb://localhost:27017` and a
database named `reelhost_test`. The test fixture empties that database before
each test and drops it after the session. Video fixtures are generated with
ffmpeg under temporary directories and are never committed.

```bash
uv run pytest
uv run ruff check .
node --check static/js/app.js
node --check static/js/player.js
```

CI installs ffmpeg, starts MongoDB and Redis services, and runs pytest.

## Screenshots

Taken from a local Docker run seeded with the owner's portfolio videos and the coursedeck
lesson intros.

![Demo: public home, search, watch page and a channel](docs/screenshots/demo.gif)

| Public home | Watch page (HLS, auto quality) |
|---|---|
| ![Public video home with tag filters](docs/screenshots/public-home.png) | ![Watch page playing at 1080p](docs/screenshots/watch.png) |

| Channel | Search |
|---|---|
| ![coursedeck channel page](docs/screenshots/channel.png) | ![Search results](docs/screenshots/search.png) |

| Uploads page | Library |
|---|---|
| ![Multi-file upload with progress](docs/screenshots/upload.png) | ![Owner library](docs/screenshots/library.png) |

| API keys | Phone (390 px) |
|---|---|
| ![API key management](docs/screenshots/api-keys.png) | ![Public home on a phone](docs/screenshots/public-home-phone.png) |
