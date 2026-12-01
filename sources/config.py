import os

import pymongo
from dotenv import load_dotenv

load_dotenv()

# Run mode: development | testing | production
#   development — native Flask server, debug on
#   testing     — native Flask server, debug on
#   production  — waitress WSGI server, debug off
APP_ENV = os.environ.get("APP_ENV", "development").lower()
IS_PRODUCTION = APP_ENV == "production"
DEBUG = not IS_PRODUCTION

# The app and its MongoDB are assumed co-located (same host). Set MONGO_URI
# per environment in .env; testing may point at a remote/shared DB.
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.environ.get("DB_NAME", "reelhost")
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
PORT = int(os.environ.get("PORT", "5000"))

# Redis / RQ background jobs.
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

# Transcodes, thumbnails and HLS output live here, one directory per video.
# Never commit this directory (see .gitignore).
MEDIA_ROOT = os.environ.get("MEDIA_ROOT", "./media")

# Largest source upload accepted, in megabytes.
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "2048"))

# Public sign-up and the tighter limits for the shared demo account.
REGISTRATION_OPEN = os.environ.get("REGISTRATION_OPEN", "true").lower() == "true"
DEMO_MAX_VIDEOS = int(os.environ.get("DEMO_MAX_VIDEOS", "3"))
DEMO_MAX_UPLOAD_MB = int(os.environ.get("DEMO_MAX_UPLOAD_MB", "20"))
DEMO_MAX_SECONDS = int(os.environ.get("DEMO_MAX_SECONDS", "60"))

# HMAC key for expiring signed video links. Deliberately separate from
# SECRET_KEY so the two can be rotated independently: SECRET_KEY guards
# sessions and CSRF tokens, SIGNING_KEY only mints playback links.
SIGNING_KEY = os.environ.get("SIGNING_KEY", "")

if IS_PRODUCTION and not SIGNING_KEY:
    raise RuntimeError("SIGNING_KEY must be set when APP_ENV=production")
if IS_PRODUCTION and SIGNING_KEY == SECRET_KEY:
    raise RuntimeError("SIGNING_KEY must differ from SECRET_KEY")

# Site identity — used for SEO meta tags, canonical URLs, robots/sitemap.
SITE_NAME = os.environ.get("SITE_NAME", "reelhost")
SITE_URL = os.environ.get("SITE_URL", "http://localhost:5000").rstrip("/")

_client = pymongo.MongoClient(MONGO_URI)
db = _client[DB_NAME]
