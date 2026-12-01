"""Closed sign-up and the reusable demo-account guard."""

import pytest
from flask_login import login_user
from werkzeug.exceptions import Forbidden

from modules import users
from scripts.create_demo_user import create_demo_user
from sources.auth import User, forbid_demo


def test_closed_registration_returns_404_and_creates_no_user(client, db, monkeypatch):
    monkeypatch.setattr("reelhost.config.REGISTRATION_OPEN", False)

    assert client.get("/register").status_code == 404
    assert client.post("/register", data={
        "email": "new@example.com", "password": "password123",
    }).status_code == 404
    assert db.users.count_documents({}) == 0


def test_closed_registration_hides_links(client, monkeypatch):
    monkeypatch.setattr("reelhost.config.REGISTRATION_OPEN", False)

    for path in ("/", "/login"):
        page = client.get(path)
        assert b'href="/register"' not in page.data


def test_open_registration_keeps_existing_behavior(client, db, monkeypatch):
    monkeypatch.setattr("reelhost.config.REGISTRATION_OPEN", True)

    assert client.get("/register").status_code == 200
    assert b'href="/register"' in client.get("/login").data
    assert client.post("/register", data={
        "email": "new@example.com", "password": "password123",
    }).status_code == 302
    assert users.get_by_email(db, "new@example.com")


def test_demo_user_script_creates_and_updates_the_same_account(db):
    user_id = create_demo_user("demo@example.com", "password123")
    doc = users.get_by_email(db, "demo@example.com")
    assert doc["is_demo"] is True
    assert users.verify_password(doc, "password123")

    updated_id = create_demo_user("demo@example.com", "new-password123")
    assert updated_id == user_id
    doc = users.get_by_email(db, "demo@example.com")
    assert users.verify_password(doc, "new-password123")
    assert db.users.count_documents({}) == 1


@pytest.mark.parametrize("is_demo,blocked", [(True, True), (False, False)])
def test_forbid_demo_guard(app, db, is_demo, blocked):
    user_id = users.create_user(db, "guard@example.com", "password123")
    db.users.update_one({"_id": user_id}, {"$set": {"is_demo": is_demo}})
    with app.test_request_context():
        login_user(User(users.get_by_email(db, "guard@example.com")))
        if blocked:
            with pytest.raises(Forbidden):
                forbid_demo()
        else:
            assert forbid_demo() is None
