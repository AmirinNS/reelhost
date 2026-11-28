# CLAUDE.md — reelhost

Self-hosted video host: upload, multi-quality HLS streaming, thumbnails, signed links and embeds.

## Stack

- **Backend:** Flask (`reelhost.py` entrypoint, thin routes)
- **Database:** MongoDB via PyMongo — direct driver calls, **no ORM**
- **Frontend:** Jinja2 templates + Bootstrap 5 (CDN) + vanilla JS

## Python environment (mandatory)

Never use system python/pip or bare virtualenvs. Always use `uv`:

    uv run python <script>
    uv add <package>
    uv run pytest
    uv run ruff check .

## Architecture rules

- Functional only. No classes for business logic or views. A class is allowed only when a framework demands one (for example `flask-login`'s `User(UserMixin)`), for a custom exception type, or for a `frozen=True` dataclass value object.
- Business logic lives in `modules/` as pure functions that take `db` explicitly.
- Route handlers stay thin: parse request → call a `modules/` function → render/return.
- Shared helpers and config live in `sources/`.
- Shared page chrome (navbar, footer) lives in `templates/_navbar.html` / `templates/_footer.html`, pulled in with `{% include %}`.
- Baseline SEO lives in `base.html` (meta/OG/Twitter/canonical) + `sources/seo.py` (defaults, `canonical_url()`) + `/robots.txt` and `/sitemap.xml` routes. Override per page via `{% block title %}` / `{% block meta_description %}`. JSON-LD and dynamic sitemaps come from the `add-capability` skill (seo).
- All imports at the top of the file. Never import inside a function.
- 4-space indentation.
- If you add a Python dependency, run `uv add <package>` (or `uv add --dev <package>` for dev tools).
- Stack changes (different framework/DB) require explicit user approval.
- Use the `python-development` skill when writing or editing Python. It carries the depth these bullets cannot: PEP 8 specifics, error handling at trust boundaries, stdlib choices, and the footguns to check for.

## Run modes

`APP_ENV` (in `.env`) selects the mode. One mode-aware entrypoint:

- **development** (default) — native Flask server, debug on
- **testing** — native Flask server, debug on
- **production** — waitress WSGI server, debug off

The native Flask server is dev/testing only; production is served by waitress (`sources/config.py` sets `IS_PRODUCTION`/`DEBUG`, the entrypoint picks the server). The app and MongoDB are assumed co-located (same host); set `MONGO_URI` per environment in `.env` (testing may point at a remote/shared DB) — never hardcode it.

    # development
    uv run python reelhost.py
    # production (waitress)
    APP_ENV=production uv run python reelhost.py
    # http://localhost:5000

## Plans

Feature plans go in `plans/` as kebab-case markdown.
