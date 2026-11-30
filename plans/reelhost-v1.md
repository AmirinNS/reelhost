# Plan: reelhost v1

## Goal

A small self-hosted video host for the public portfolio. Users upload a video, a background worker turns it into multi-quality HLS with thumbnails, and the owner shares it through expiring signed links or an embed on allowed sites. The later e-learning repo uses reelhost as its video backend through a small API.

## Hard rules (every phase, every worker)

- Clean room. Never read, copy or reference employer code. Every media setting comes from the public sources in "Streaming settings and sources" below.
- House style from `CLAUDE.md`: Flask, PyMongo without an ORM, Bootstrap 5 CDN, vanilla JS, functional `modules/` taking `db` explicitly, thin routes, imports at the top, uv.
- Never commit secrets, `.env`, uploaded media, or generated HLS output.
- Every phase ends green on `uv run pytest` and a real run of the affected flow.

## Streaming settings and sources

Every media setting below comes from a public specification or the FFmpeg documentation. No setting depends on any private product.

- Quality ladder: 360p, 720p and 1080p rungs (640x360, 1280x720, 1920x1080). These sizes appear in the example bit rate ladder of Apple's HLS Authoring Specification for Apple Devices (https://developer.apple.com/documentation/http-live-streaming/hls-authoring-specification-for-apple-devices). Rungs above the source height are skipped to avoid upscaling.
- Video: H.264 with `libx264`, `-preset medium` and `-crf 23`. The FFmpeg H.264 guide (https://trac.ffmpeg.org/wiki/Encode/H.264) documents CRF 23 and preset medium as the encoder defaults. Each rung also gets a `-maxrate` ceiling of about 0.8, 2.4 and 4.8 Mb/s, set below Apple's example rates to keep storage small for a self-hosted demo.
- Audio: AAC-LC stereo at 128 kb/s with FFmpeg's native `aac` encoder (https://trac.ffmpeg.org/wiki/Encode/AAC). Apple's authoring specification lists AAC-LC as a supported HLS audio format. Sources without an audio stream produce video-only output.
- Packaging: HLS video on demand with 6 second segments, a full playlist ending in `#EXT-X-ENDLIST`, and one master playlist listing each rung with `BANDWIDTH` and `RESOLUTION`. The 6 second target duration is the value Apple's authoring specification recommends. The playlist tags are defined in RFC 8216, HTTP Live Streaming (https://www.rfc-editor.org/rfc/rfc8216). FFmpeg's `hls` muxer writes all of it (`-hls_time`, `-hls_playlist_type vod`, `-master_pl_name`, `-var_stream_map`; https://ffmpeg.org/ffmpeg-formats.html#hls-2), so the bandwidth values come from the real encode.
- Scrub previews: one frame every 10 seconds at 160 px wide, tiled into one sprite sheet, and a WebVTT file (https://www.w3.org/TR/webvtt1/) whose cues point at each tile with a spatial `#xywh=` fragment from Media Fragments URI 1.0 (https://www.w3.org/TR/media-frags/).
- Playback: hls.js (https://github.com/video-dev/hls.js) in browsers without native HLS, and the native `<video>` element in Safari.
- Delivery: files live on local disk under `MEDIA_ROOT` in v1. Access uses expiring HMAC-SHA256 tokens (Python `hmac`, https://docs.python.org/3/library/hmac.html), carried into every playlist URI so segments stay authorised without cookies.

## Scope

- In scope: accounts, upload, background transcoding with RQ and Redis, HLS ladder, poster and scrub thumbnails, video library, watch page with an hls.js player, privacy (private, unlisted, public), signed expiring links, embeds with a per-video domain allowlist, a small API key based JSON API for the e-learning repo, Docker Compose, CI, landing page and README.
- Out of scope for v1: object storage (S3/Spaces), DRM or HLS AES encryption, live streaming, captions upload, analytics beyond a view count, payments, comments, likes, subscriptions, recommendations beyond tag matching, transcoding farm or GPU encoding, resumable uploads.

## Approach

### Phase A: Baseline, auth and infrastructure

1. `git init`, keep the scaffold's `/health`, add `tests/conftest.py` with pytest fixtures that use a real local Mongo database `reelhost_test`, dropped per session.
2. Add auth with the `add-capability` skill (`auth`): register, login, logout, CSRF, rate limiting.
3. Add `tests/test_clean_room.py` that fails if any tracked file contains a hashed denylist of employer names, hosts and bucket names (same approach as tradebook).
4. `uv add rq redis`; `uv add --dev pytest fakeredis`.
5. `sources/config.py`: `REDIS_URL`, `MEDIA_ROOT` (default `./media`, gitignored), `MAX_UPLOAD_MB` (default 2048), `SIGNING_KEY` (required in production, separate from `SECRET_KEY`). Add them to `.env.example`.
6. `docker-compose.yml` with `mongo`, `redis`, `web` (waitress) and `worker` (`uv run rq worker reelhost`) sharing a `media` volume; `Dockerfile` with ffmpeg installed.
7. `.github/workflows/ci.yml`: uv sync, start Mongo and Redis services, install ffmpeg, `uv run pytest`.
→ Verify: `uv run pytest` passes; `docker compose up` serves `/health` 200 and the worker logs that it is listening on queue `reelhost`.

### Phase B: Upload and transcoding pipeline

1. Test first in `tests/test_media_probe.py`: `probe(path)` returns duration, width, height, has_audio for a generated fixture (`ffmpeg -f lavfi testsrc` plus `sine`, made in a session fixture, never committed), and raises `InvalidMedia` for a text file renamed `.mp4`.
2. `modules/media_probe.py`: `probe(path)` with `ffprobe -print_format json`.
3. Test first in `tests/test_ladder.py`: `ladder_for(height)` returns only rungs at or below the source (a 480p source gets 360p only plus a source-height rung capped at 480p; a 1080p source gets 360, 720, 1080).
4. `modules/ladder.py`: rung table from "Streaming settings and sources" and `ladder_for(height)`.
5. `modules/transcode.py`: `build_hls_command(src, out_dir, rungs, has_audio)` returns the ffmpeg argument list (one `-filter_complex` split and scale, `-var_stream_map`, `-master_pl_name master.m3u8`, `-hls_time 6`, `-hls_playlist_type vod`, segment names `v%v/seg_%05d.ts`). Unit-test the argument list for the audio and no-audio cases.
6. `modules/thumbnails.py`: poster at 10 percent of duration (`poster.jpg`, 1280 wide) and a scrub sprite: frames every 10 s at 160 px in a 10-column `sprite.jpg`, plus `thumbs.vtt` with `#xywh=` fragments. Unit-test the VTT text for a 25 s duration.
7. `modules/videos.py`: `create_video(db, owner_id, title, filename)`, `set_status(db, video_id, status, **fields)`, `list_videos(db, owner_id)`, `get_video(db, video_id)`, `delete_video(db, video_id)` (removes `MEDIA_ROOT/<id>/`). Status flow: `uploaded → queued → processing → ready` or `failed` with an error message.
8. `modules/jobs.py`: `process_video(video_id)` is the RQ job: probe, transcode, thumbnails, write `duration`, `width`, `height`, `rungs`, then `ready`. Any exception sets `failed` with the stderr tail and keeps the original upload for retry. `enqueue_video(queue, video_id)` with a job timeout from duration.
9. Routes in `reelhost.py`: `GET/POST /upload` (login required, streams the file to `MEDIA_ROOT/<id>/source.<ext>`, rejects over `MAX_UPLOAD_MB` and files that fail `probe`), `POST /videos/<id>/retry`, `POST /videos/<id>/delete` (owner only).
10. Integration test with fakeredis and `Queue(is_async=False)`: upload a 12 s fixture, the job runs, status is `ready`, `master.m3u8` lists the expected rungs, each variant playlist has `#EXT-X-ENDLIST`.
→ Verify: run the real stack, upload a phone video and a no-audio clip, both reach `ready`; a corrupt file is rejected at upload; a job killed mid-transcode ends `failed` with a readable message, and Retry then reaches `ready`.

### Phase C: Library, watch page and signed delivery

1. Test first in `tests/test_signing.py`: `sign(video_id, expires_at)` and `verify(video_id, token)` with HMAC-SHA256 over `video_id|expires_at` using `SIGNING_KEY`; expired, tampered and other-video tokens fail; comparison uses `hmac.compare_digest`.
2. `modules/signing.py` with those two functions.
3. `GET /v/<id>/hls/<path>`: serves files under `MEDIA_ROOT/<id>/hls/` only (reject `..` and absolute paths through `werkzeug.security.safe_join`). Access rule: owner session, or `public`, or a valid `t` token. For `.m3u8` responses, rewrite each URI line to carry the same `t` so segments and variant playlists stay authorised. Correct content types for `.m3u8`, `.ts`, `.jpg`, `.vtt`. Tests for each access case and for path traversal.
4. Privacy field on videos: `private` (owner and signed links), `unlisted` (anyone with the page URL, token minted per page view), `public` (also listed on the owner's public channel page).
5. Library page `/videos`: the owner's videos with status, duration, privacy, and Retry or Delete.
6. Watch page `/watch/<id>`: native `<video>` with hls.js from jsDelivr (pinned version) and native HLS fallback on Safari, poster, quality menu (Auto plus each rung), scrub preview from `thumbs.vtt`, keyboard shortcuts. The page mints a token valid for `duration + 2 h`.
7. Share dialog: owner creates a signed link with an expiry (1 hour, 1 day, 7 days) and copies it.
→ Verify: in a real browser, play each rung, switch quality, seek with scrub preview; a private video plays from a signed link in a private window and stops working after expiry; a tampered token gets 403.

### Phase C2: Demo mode and closed sign-up

Goal: a recruiter can try the real upload pipeline with a shared demo login, without being able to fill the server's disk, and sign-up can be closed in the app itself (not only at Cloudflare).

1. `sources/config.py`: `REGISTRATION_OPEN` (default `true`; production sets `false`), `DEMO_MAX_VIDEOS` (default 3), `DEMO_MAX_UPLOAD_MB` (default 20), `DEMO_MAX_SECONDS` (default 60). Add them to `.env.example`.
2. Test first in `tests/test_registration.py`: with `REGISTRATION_OPEN=false`, `GET /register` and `POST /register` return 404 and no user is created; the login page hides the "Create account" link. With `true`, today's behaviour is unchanged.
3. Users get an `is_demo` boolean (default false). `scripts/create_demo_user.py --email <e>` creates or updates the demo account, reads the password from a prompt (never from arguments or files), and sets `is_demo: true`.
4. Test first in `tests/test_demo_limits.py`: a demo user is refused with a plain message when they already have `DEMO_MAX_VIDEOS` videos, when the file is over `DEMO_MAX_UPLOAD_MB`, and when the probed duration is over `DEMO_MAX_SECONDS` (the file and document are removed). Demo users cannot open the API keys pages (Phase D adds them; refuse with 403 there). Non-demo users keep the normal limits.
5. `modules/videos.py` and the upload route: apply the demo limits; the size check runs while streaming, the duration check right after `probe`.
6. `scripts/reset_demo.py`: deletes every video owned by demo users (documents and `MEDIA_ROOT/<id>/`), prints how many were removed, and exits 0 when there is nothing to do. Test it in `tests/test_reset_demo.py`. It never touches non-demo users' videos.
7. UI: when a demo user is logged in, a slim banner under the navbar says "Demo account: up to 3 videos, 20 MB and 60 seconds each. Uploads are cleared every night." Styled per `DESIGN.md`.
→ Verify: `uv run pytest` passes; on the real stack, log in as a demo user, upload a 10 s clip to `ready`, see the 4th upload, a 30 MB file and a 90 s clip refused with plain messages, run `scripts/reset_demo.py` and see only the demo uploads removed; with `REGISTRATION_OPEN=false`, `/register` returns 404.

### Phase D: Embeds and the e-learning API

1. `GET /embed/<id>`: minimal player page for iframes. Per-video `embed_domains` list; the response sets `Content-Security-Policy: frame-ancestors <domains>` (or `'none'` when empty) and still needs a token for private videos.
2. Embed code box on the watch page (iframe snippet with width, height and `allowfullscreen`).
3. API keys: `modules/api_keys.py` creates and revokes per-user keys, stored as SHA-256 hashes, shown once.
4. JSON API under `/api/v1` (key in `Authorization: Bearer`): `GET /videos`, `GET /videos/<id>` (status, duration, rungs, poster URL), `POST /videos/<id>/links` returning a signed playlist URL and embed URL with a requested expiry (max 7 days). Errors use the scaffold's JSON error handler.
5. Tests for key hashing, revoked keys, cross-user access (404), and expiry caps.
→ Verify: a local static HTML page on an allowed origin embeds a private video through an API-minted link; the same embed on a non-allowed origin is blocked by the browser.

### Phase E: Public showcase, docs and demo

Goal: anonymous visitors (recruiters) land on a public, browsable video site filled with free-license videos, search and filter it, and watch with an up-next list. Owner pages stay as built in Phases C and D. Public pages use the dark tokens (see `design/reelhost-v1/DECISIONS.md`, "Public pages").

1. Tags: videos get a `tags` list (lower-case, at most 5, each at most 24 characters). The upload form and an "Edit details" dialog on the watch page let the owner set title, description and tags. Test first in `tests/test_tags.py` (normalising, limits, owner only).
2. Public home at `/` (replaces the scaffold item list): dark navbar with the brand, a search box and "Sign in" (or the owner's menu when logged in); a short intro line ("Self-hosted video streaming, built with Flask, ffmpeg and HLS" with links to the GitHub repo and an About section); a row of tag chips (All plus the most used tags); "Newest" and "Most viewed" tabs; the poster grid of `public` + `ready` videos only, 24 per page with a "Load more" link. Empty state when there are no public videos. Test first in `tests/test_public_home.py`: private, unlisted and not-ready videos never appear; tag and sort filters work; anonymous access works.
3. Search at `/search?q=`: a MongoDB text index on title, description and tags, public and ready videos only, results in the same grid with the query echoed and a plain empty state. Queries are capped at 100 characters. Tests for matching, the public-only rule and an empty query redirecting to `/`.
4. Watch page for anonymous viewers: public videos play without login; the "In this library" rail becomes "Up next" for viewers, listing other public videos that share a tag first, then the most viewed, up to 12. The view count increments at most once per browser session per video. A credit line under the description shows the video's `credit` and `license` fields when set (for example "Big Buck Bunny, Blender Foundation, CC BY 3.0" with a link).
5. Channel page `/c/<channel>` (from Phase C step 4) uses the same dark grid with a header (name, video count) and links from each watch page.
6. `scripts/seed_demo.py --manifest scripts/demo_videos.json`: for each entry (`url`, `title`, `description`, `tags`, `credit`, `license`, `license_url`) download to a temporary file, create a `public` video owned by a "reelhost demo" showcase user, and run the normal transcode job. It skips entries already seeded (by URL), runs from the server shell (not through the web upload limit), and never stores the downloaded originals beyond the normal `source.*` file. Tests use a local file URL and a stub manifest; no network in tests.
7. `scripts/demo_videos.json`: a mix chosen by the owner on 2026-11-30: Blender open movies (CC BY, credit required) plus 8 to 10 short Pexels or Pixabay clips (their free licenses). The orchestrator fills in the verified download URLs and licences before seeding; the worker does not download anything from the internet.
8. `docs/assets.md`: one row per demo video with title, creator, licence and source link.
9. README: what it does, a link to the live site, architecture diagram (web, worker, Redis, Mongo, disk, Cloudflare Tunnel), quick start with Docker Compose, API examples, security notes (signed links, frame-ancestors, upload limits, demo limits), screenshots and a 30 second demo GIF.
→ Verify: `uv run pytest` passes; on the real stack, seed two short local clips through a stub manifest, then as an anonymous visitor in a fresh browser context: browse the home grid, filter by a tag, search by title, play a video, see Up next and the credit line, open the channel page; check 390 px and 1440 px layouts and keyboard access per DECISIONS.md.

## UI / Design

- Prototype: required. New product with no `DESIGN.md`.
- Design question: what do the library, watch page and embed player look like, and how does the share and embed flow sit on the watch page (side panel, modal, or tabs)?
- Next step after plan review: run `prototype-ui`, approve a direction, write `DESIGN.md` and `design/reelhost-v1/DECISIONS.md`. Phase C to E UI steps build to that file.

## Schema / Data Changes

- `users`: from the auth capability.
- `videos`: `_id`, `owner_id`, `title`, `description`, `privacy`, `status`, `error`, `source_name`, `duration`, `width`, `height`, `rungs`, `embed_domains`, `views`, `created_at`, `ready_at`. Indexes on `owner_id, created_at` and `privacy, status`.
- `api_keys`: `_id`, `owner_id`, `key_hash` (unique), `label`, `created_at`, `revoked_at`.
- Disk: `MEDIA_ROOT/<video_id>/source.<ext>`, `hls/master.m3u8`, `hls/v<n>/…`, `poster.jpg`, `sprite.jpg`, `thumbs.vtt`.

## Acceptance Criteria

- [ ] Upload of a valid video reaches `ready` with only rungs at or below the source height, 6 s segments, and a master playlist ffmpeg wrote.
- [ ] Videos without audio transcode and play.
- [ ] Invalid or oversized uploads are rejected before queueing; failed jobs show the reason and can be retried.
- [ ] Private videos play only for the owner or with a valid unexpired token; tampered, expired and other-video tokens get 403; path traversal gets 404.
- [ ] Watch page plays in Chrome and Safari, with quality switching and scrub previews.
- [ ] Embeds work only on listed domains.
- [ ] API keys are stored hashed; the API mints links with a capped expiry and cannot reach another user's videos.
- [ ] `uv run pytest` and CI pass; `docker compose up` runs web and worker.
- [ ] No employer code or names in the repo (clean-room test passes).

## Tests

- Unit: probe, ladder, ffmpeg command builder, VTT builder, signing, API keys.
- Integration: upload to `ready` with fakeredis and a synchronous queue; delivery access matrix; path traversal; API.
- Manual: real browser playback, signed link expiry, embed allowlist, Docker Compose stack.
- Location: `tests/`. Fixtures are generated with ffmpeg at test time, never committed.

## Rollback

Each phase is a separate commit on a new repo. Revert the phase commit. Media lives outside git; deleting `MEDIA_ROOT/<id>/` and the `videos` document removes a video.

## Dependencies

- Add: `rq`, `redis`; dev: `pytest`, `fakeredis`. Auth capability dependencies as that bundle adds them.
- System: ffmpeg and ffprobe (7.x locally, Debian package in Docker), Redis 7 (Docker locally, since it is not installed on this Mac), MongoDB 7.
- Frontend: hls.js from jsDelivr, pinned.

## Decisions Log

| Decision | Chosen | Alternatives Considered | Why |
|----------|--------|------------------------|-----|
| Repo name | reelhost | tayang, siaran, reelhost | User preference |
| Background jobs | RQ + Redis | Mongo-backed worker, RQ + Redis, in-process thread | User preference |
| Accounts | Multi-user accounts | Multi-user accounts, single admin | User preference; fits the e-learning repo consuming it |
| Player | hls.js + native `<video>` | hls.js + native `<video>`, Video.js | User preference |
| Source of streaming settings | Public specifications and FFmpeg documentation, cited per setting | Settings without a cited source | User preference (2026-11-30); every value can be traced to a public document |
| Storage | Local disk under `MEDIA_ROOT` | S3/Spaces via add-capability storage | Self-hosted demo stays one `docker compose up`; upgrade path is the storage capability in a later version |
| Master playlist | Written by ffmpeg (`-master_pl_name`, `-var_stream_map`) | Hand-written master file | Bandwidth and codecs come from the real encode instead of fixed numbers |
| Ladder | Skip rungs above source height | Always 360/720/1080 | Avoids upscaling and wasted storage |
| Scrub thumbnails | One sprite plus `#xywh` VTT | One JPEG per frame | One request instead of hundreds |
| Access control | HMAC-signed expiring token, propagated by rewriting playlists | Session only, signed per-segment URLs pre-written to disk | Works for embeds and the API without cookies; playlists on disk stay token-free |
| Embed restriction | CSP `frame-ancestors` per video | Referer checks | Enforced by the browser and not trivially spoofed |
| Recruiter access | Shared demo login with tight limits and a nightly reset, plus public demo videos | Open sign-up, no demo, video-only README | Owner decision 2026-11-30: recruiters can try the real pipeline without risk to the home server's disk and CPU |
| Closing sign-up | `REGISTRATION_OPEN` setting in the app, plus a Cloudflare WAF rule in production | WAF only, Cloudflare Access | Defence in depth; Access is not set up on the account |
| Public face | Dark public home with search, tag chips, Newest and Most viewed, Up next and channel pages, seeded with Blender open movies and Pexels or Pixabay clips | Landing page only, light public pages | Owner decision 2026-11-30: recruiters can browse and watch like a real video site |
| Tests against Mongo | Real local Mongo test DB | mongomock | Same as tradebook; catches real query behaviour |
