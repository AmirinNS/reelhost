"""Per-user API keys. Only SHA-256 hashes are stored."""
import hashlib
import secrets

from bson.errors import InvalidId
from bson.objectid import ObjectId

from sources.functions import utcnow

KEY_BYTES = 32


def ensure_indexes(db):
    db.api_keys.create_index("key_hash", unique=True)
    db.api_keys.create_index([("owner_id", 1), ("created_at", -1)])


def _hash(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def create_key(db, owner_id, label):
    """Return (raw key, document). The raw key is only available here."""
    raw = secrets.token_urlsafe(KEY_BYTES)
    document = {
        "owner_id": _object_id(owner_id),
        "key_hash": _hash(raw),
        "label": (label or "API key").strip()[:80] or "API key",
        "created_at": utcnow(),
        "revoked_at": None,
    }
    result = db.api_keys.insert_one(document)
    return raw, db.api_keys.find_one({"_id": result.inserted_id})


def verify_key(db, raw):
    """The key's owner document, or None for unknown and revoked keys."""
    if not raw:
        return None
    return db.api_keys.find_one({"key_hash": _hash(raw), "revoked_at": None})


def list_keys(db, owner_id):
    """Active and revoked key metadata. Hashes are not exposed to callers."""
    return list(db.api_keys.find(
        {"owner_id": _object_id(owner_id)}, {"key_hash": 0}
    ).sort([("created_at", -1), ("_id", -1)]))


def revoke_key(db, owner_id, key_id):
    """Revoke one of this owner's keys. True when it was active."""
    try:
        object_id = _object_id(key_id)
    except InvalidId:
        return False
    result = db.api_keys.update_one(
        {"_id": object_id, "owner_id": _object_id(owner_id), "revoked_at": None},
        {"$set": {"revoked_at": utcnow()}},
    )
    return result.modified_count == 1


def _object_id(value):
    return value if isinstance(value, ObjectId) else ObjectId(str(value))
