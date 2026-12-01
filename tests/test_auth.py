"""Auth capability checks: register, login, logout, CSRF, rate limiting."""

import pytest

from reelhost import limiter

EMAIL = "user@example.com"
PASSWORD = "password123"


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_register_login_logout_flow(client):
    response = client.post("/register", data={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")

    response = client.get("/")
    assert EMAIL.encode() in response.data

    response = client.get("/logout")
    assert response.status_code == 302

    response = client.post("/login", data={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")


def test_login_with_wrong_password_is_rejected(client):
    client.post("/register", data={"email": EMAIL, "password": PASSWORD})
    client.get("/logout")

    response = client.post("/login", data={"email": EMAIL, "password": "wrong-password"})
    assert response.status_code == 200
    assert b"Invalid email or password." in response.data


def test_duplicate_email_is_rejected(client):
    client.post("/register", data={"email": EMAIL, "password": PASSWORD})
    client.get("/logout")

    response = client.post("/register", data={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    assert b"already registered" in response.data


def test_short_password_is_rejected(client):
    response = client.post("/register", data={"email": EMAIL, "password": "short"})
    assert response.status_code == 200
    assert b"at least 8 characters" in response.data


def test_login_required_route_redirects_to_login(client):
    response = client.get("/logout")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_open_redirect_in_next_is_ignored(client):
    client.post("/register", data={"email": EMAIL, "password": PASSWORD})
    client.get("/logout")

    response = client.post("/login?next=https://evil.example.com/steal", data={
        "email": EMAIL,
        "password": PASSWORD,
    })
    assert response.headers["Location"].endswith("/")


@pytest.mark.parametrize("target", ["//evil.example.com", "/\\evil.example.com", "\\\\evil.example.com"])
def test_backslash_and_protocol_relative_next_is_ignored(client, target):
    client.post("/register", data={"email": EMAIL, "password": PASSWORD})
    client.get("/logout")

    response = client.post("/login", query_string={"next": target}, data={
        "email": EMAIL,
        "password": PASSWORD,
    })
    assert response.headers["Location"].endswith("/")


def test_csrf_token_is_required_for_post(app):
    """With CSRF re-enabled, a POST without the token is rejected (400)."""
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        with app.test_client() as csrf_client:
            response = csrf_client.post("/login", data={
                "email": EMAIL,
                "password": PASSWORD,
            })
            assert response.status_code == 400

            page = csrf_client.get("/login")
            assert b'name="csrf_token"' in page.data
    finally:
        app.config["WTF_CSRF_ENABLED"] = False


def test_login_is_rate_limited(client):
    client.post("/register", data={"email": EMAIL, "password": PASSWORD})
    client.get("/logout")

    original_enabled = limiter.enabled
    limiter.enabled = True
    try:
        statuses = [
            client.post("/login", data={"email": EMAIL, "password": "nope"}).status_code
            for _ in range(12)
        ]
    finally:
        limiter.enabled = original_enabled
    assert 429 in statuses


def test_navbar_shows_auth_state(logged_in_client):
    """A logged-in session shows the email and a Log out link."""
    response = logged_in_client.get("/")
    assert EMAIL.encode() in response.data
    assert b">Log out<" in response.data


def test_navbar_shows_guest_state(client):
    response = client.get("/")
    assert b">Sign in<" in response.data
    assert b">Register<" not in response.data
    assert b">Register<" in client.get("/login").data


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_auth_pages_render(client, method):
    response = client.open("/register", method=method)
    assert response.status_code == 200
