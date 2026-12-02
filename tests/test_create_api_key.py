"""Mint API keys for existing non-demo accounts from the command line."""

import sys

import pytest

from modules import api_keys, users
from scripts import create_api_key


def test_unknown_email_raises_without_creating_an_account(db):
    with pytest.raises(ValueError, match="No account found"):
        create_api_key.mint_key(db, "missing@example.com")
    assert db.users.count_documents({}) == 0
    assert db.api_keys.count_documents({}) == 0


def test_demo_account_raises_without_creating_a_key(db):
    user_id = users.create_user(db, "demo@example.com", "password123")
    db.users.update_one({"_id": user_id}, {"$set": {"is_demo": True}})

    with pytest.raises(ValueError, match="Demo accounts"):
        create_api_key.mint_key(db, "demo@example.com")
    assert db.api_keys.count_documents({}) == 0


def test_showcase_account_gets_a_verifiable_key(db):
    user_id = users.ensure_showcase_account(db, "coursedeck@example.com", "CourseDeck")

    raw = create_api_key.mint_key(db, "coursedeck@example.com")

    assert api_keys.verify_key(db, raw)["owner_id"] == user_id
    document = db.api_keys.find_one({"owner_id": user_id})
    assert document["label"] == "coursedeck"


def test_main_prints_only_the_key_on_stdout(db, monkeypatch, capsys):
    user_id = users.ensure_showcase_account(db, "coursedeck@example.com")
    monkeypatch.setattr(create_api_key, "db", db)
    monkeypatch.setattr(sys, "argv", [
        "create_api_key.py", "--email", "coursedeck@example.com",
        "--label", "Course app",
    ])

    assert create_api_key.main() == 0

    captured = capsys.readouterr()
    assert captured.out.endswith("\n")
    assert len(captured.out.splitlines()) == 1
    assert api_keys.verify_key(db, captured.out.strip())["owner_id"] == user_id
    assert "shown once" in captured.err
    assert db.api_keys.find_one({"owner_id": user_id})["label"] == "Course app"


def test_main_reports_errors_on_stderr_and_returns_one(db, monkeypatch, capsys):
    monkeypatch.setattr(create_api_key, "db", db)
    monkeypatch.setattr(sys, "argv", [
        "create_api_key.py", "--email", "missing@example.com",
    ])

    assert create_api_key.main() == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "No account found" in captured.err
