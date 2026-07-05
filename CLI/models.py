"""
Domain models.
Thin wrappers around database rows — no ORM, just clean Python.
"""
from flask_login import UserMixin
from parking_system.database import get_db


class User(UserMixin):
    def __init__(self, user_id, username, first_name, last_name, email, created_at=None):
        self.id = user_id
        self.username = username
        self.first_name = first_name
        self.last_name = last_name
        self.email = email
        self.created_at = created_at

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    # ── Factory methods ───────────────────────────────────────────────────────

    @staticmethod
    def get_by_id(user_id):
        row = get_db().execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return User._from_row(row) if row else None

    @staticmethod
    def get_by_username(username):
        row = get_db().execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        return User._from_row(row) if row else None

    @staticmethod
    def _from_row(row):
        return User(
            user_id=row["user_id"],
            username=row["username"],
            first_name=row["first_name"],
            last_name=row["last_name"],
            email=row["email"],
            created_at=row["created_at"],
        )