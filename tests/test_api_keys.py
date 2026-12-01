"""API keys are random, stored hashed and revoked per owner."""
import hashlib

from modules import api_keys, users


def test_keys_are_shown_once_and_only_hashes_are_stored(db, user_id):
    raw, document = api_keys.create_key(db, user_id, "Course app")
    stored = db.api_keys.find_one({"_id": document["_id"]})

    assert raw not in str(document)
    assert stored["key_hash"] == hashlib.sha256(raw.encode()).hexdigest()
    assert api_keys.verify_key(db, raw)["owner_id"] == user_id
    assert len(raw) >= 32


def test_revoked_and_unknown_keys_do_not_authenticate(db, user_id):
    raw, document = api_keys.create_key(db, user_id, "Old app")
    assert api_keys.verify_key(db, "not-a-key") is None
    api_keys.revoke_key(db, user_id, document["_id"])
    assert api_keys.verify_key(db, raw) is None
    assert api_keys.revoke_key(db, user_id, document["_id"]) is False


def test_one_owner_cannot_revoke_another_owners_key(db, user_id):
    other = users.create_user(db, "other@example.com", "password123")
    _, document = api_keys.create_key(db, other, "Other app")
    assert api_keys.revoke_key(db, user_id, document["_id"]) is False
    assert db.api_keys.find_one({"_id": document["_id"]})["revoked_at"] is None


def test_key_pages_need_a_login(client):
    assert client.get("/api-keys").status_code == 302


def test_keys_can_be_created_listed_and_revoked(owner_client, db, user_id):
    page = owner_client.post("/api-keys", data={"label": "Course app"})
    assert page.status_code == 302
    body = owner_client.get("/api-keys").data.decode()
    assert "Course app" in body
    assert "API keys" in body
    assert "Copy it now" in body
    assert "Copy it now" not in owner_client.get("/api-keys").data.decode()

    document = db.api_keys.find_one({"owner_id": user_id})
    assert owner_client.post(f"/api-keys/{document['_id']}/revoke").status_code == 302
    assert api_keys.verify_key(db, "") is None


def test_demo_cannot_open_or_change_keys(client, db):
    user_id = users.create_user(db, "demo@example.com", "password123")
    db.users.update_one({"_id": user_id}, {"$set": {"is_demo": True}})
    _, document = api_keys.create_key(db, user_id, "Existing")
    client.post("/login", data={"email": "demo@example.com", "password": "password123"})
    assert client.get("/api-keys").status_code == 403
    assert client.post("/api-keys", data={"label": "No"}).status_code == 403
    assert client.post(f"/api-keys/{document['_id']}/revoke").status_code == 403
    assert db.api_keys.count_documents({}) == 1
