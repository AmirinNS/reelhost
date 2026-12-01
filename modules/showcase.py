"""Read-only public showcase queries. Every list is public and ready only."""
from pymongo import DESCENDING

PAGE_SIZE = 24
# Deep pages are capped so `skip` stays cheap and the number stays in range.
MAX_PAGE = 1000
SEARCH_LIMIT = 48
UP_NEXT_LIMIT = 12
PUBLIC_READY = {"privacy": "public", "status": "ready"}


def list_public(db, *, sort="newest", tag="", page=1, channel_slug=None):
    query = dict(PUBLIC_READY)
    if tag:
        query["tags"] = tag.strip().lower()[:24]
    if channel_slug is not None:
        owner = db.users.find_one({"channel.slug": channel_slug}, {"_id": 1})
        if owner is None:
            return [], 0
        query["owner_id"] = owner["_id"]
    order = [("views", DESCENDING), ("created_at", DESCENDING), ("_id", DESCENDING)] if sort == "views" else [
        ("created_at", DESCENDING), ("_id", DESCENDING)
    ]
    page = min(max(1, page), MAX_PAGE)
    cursor = db.videos.find(query).sort(order).skip((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    return list(cursor), db.videos.count_documents(query)


def popular_tags(db, limit=12):
    rows = db.videos.aggregate([
        {"$match": PUBLIC_READY},
        {"$unwind": "$tags"},
        {"$group": {"_id": "$tags", "count": {"$sum": 1}}},
        {"$sort": {"count": -1, "_id": 1}},
        {"$limit": limit},
    ])
    return [row["_id"] for row in rows]


def ensure_indexes(db):
    db.videos.create_index(
        [("title", "text"), ("description", "text"), ("tags", "text")],
        default_language="english",
    )


def search(db, query):
    query = query.strip()[:100]
    match = {**PUBLIC_READY, "$text": {"$search": query}}
    cursor = db.videos.find(match).sort([("created_at", DESCENDING), ("_id", DESCENDING)]).limit(SEARCH_LIMIT)
    return list(cursor), db.videos.count_documents(match)


def up_next(db, video):
    """Other public videos sharing a tag first, then the rest by views."""
    excluded = video["_id"]
    matched = db.videos.find({
        **PUBLIC_READY, "_id": {"$ne": excluded},
        "tags": {"$in": video.get("tags") or []},
    }).sort([("views", DESCENDING), ("created_at", DESCENDING)]).limit(UP_NEXT_LIMIT)
    fallback = db.videos.find({
        **PUBLIC_READY, "_id": {"$ne": excluded},
    }).sort([("views", DESCENDING), ("created_at", DESCENDING)]).limit(UP_NEXT_LIMIT * 2)
    result = []
    seen = set()
    for item in list(matched) + list(fallback):
        if item["_id"] in seen:
            continue
        seen.add(item["_id"])
        result.append(item)
        if len(result) == UP_NEXT_LIMIT:
            break
    return result
