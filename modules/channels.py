"""Channel identity. Explicit names only, never derived from an email."""
import re

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def normalize_channel_name(value):
    name = (value or "").strip()
    if not 1 <= len(name) <= 80:
        raise ValueError("Channel name must be between 1 and 80 characters.")
    return name


def channel_slug(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not SLUG_RE.fullmatch(slug):
        raise ValueError("Channel name must contain lower-case letters, digits or hyphens.")
    return slug


def ensure_indexes(db):
    db.users.create_index(
        [("channel.slug", 1)], unique=True,
        partialFilterExpression={"channel.slug": {"$exists": True}},
    )


def set_channel(db, user_id, name):
    """Set an explicit channel, raising DuplicateKeyError for a used slug."""
    slug = channel_slug(normalize_channel_name(name))
    db.users.update_one({"_id": user_id}, {"$set": {"channel": {"name": name.strip(), "slug": slug}}})
    return db.users.find_one({"_id": user_id})["channel"]


def get_channel(db, slug):
    return db.users.find_one({"channel.slug": slug})


def channel_map(db, owner_ids):
    """Channel objects keyed by owner id for public cards."""
    ids = list({owner for owner in owner_ids if owner is not None})
    return {
        user["_id"]: user["channel"]
        for user in db.users.find({"channel.slug": {"$exists": True}, "_id": {"$in": ids}})
    }
