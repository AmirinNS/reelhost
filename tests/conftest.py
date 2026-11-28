import os
import sys
from pathlib import Path

import pytest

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

from reelhost import app as flask_app
from reelhost import limiter
from sources.config import db as config_db


@pytest.fixture(scope="session", autouse=True)
def drop_test_database():
    """Drop the whole test database once the session ends."""
    yield
    config_db.client.drop_database(config_db.name)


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


@pytest.fixture
def app():
    """The Flask application under test."""
    return flask_app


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
