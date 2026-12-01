# User business logic. Pure functions, direct PyMongo. No classes here.
from werkzeug.security import check_password_hash, generate_password_hash

from sources.functions import utcnow


def create_user(db, email, password):
    """Insert a user with a hashed password; returns inserted_id.
    Raises pymongo.errors.DuplicateKeyError if the email already exists."""
    doc = {
        "email": email.strip().lower(),
        "password_hash": generate_password_hash(password),
        "created_at": utcnow(),
        "is_demo": False,
    }
    return db.users.insert_one(doc).inserted_id


def get_by_email(db, email):
    return db.users.find_one({"email": email.strip().lower()})


def verify_password(user_doc, password):
    if not user_doc:
        return False
    return check_password_hash(user_doc["password_hash"], password)
