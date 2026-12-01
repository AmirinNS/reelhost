# flask-login wiring. The User is a thin wrapper over the Mongo user document
# (flask-login needs an object with get_id()). This is the one sanctioned class.
from bson.errors import InvalidId
from bson.objectid import ObjectId
from flask import abort
from flask_login import LoginManager, UserMixin, current_user

from sources.config import db

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.login_message_category = "warning"


class User(UserMixin):
    def __init__(self, doc):
        self.doc = doc

    def get_id(self):
        return str(self.doc["_id"])

    @property
    def email(self):
        return self.doc.get("email")

    @property
    def is_demo(self):
        return bool(self.doc.get("is_demo", False))


@login_manager.user_loader
def load_user(user_id):
    try:
        doc = db.users.find_one({"_id": ObjectId(user_id)})
    except InvalidId:
        # A malformed session cookie yields an id that is not a valid ObjectId.
        return None
    return User(doc) if doc else None


def forbid_demo():
    """Refuse a shared demo account. Call from routes that demo users cannot use."""
    if current_user.is_authenticated and current_user.is_demo:
        abort(403)


def init_login(app):
    login_manager.init_app(app)
    db.users.create_index("email", unique=True)
