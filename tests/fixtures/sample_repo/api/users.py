"""User service used by the HTTP layer."""

from api.db import Database


class UserService:
    """Creates and looks up users."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def create_user(self, email: str, password: str) -> int:
        """Hash the password and insert a new user row."""
        hashed = hash_password(password)
        return self.db.insert("users", {"email": email, "password": hashed})

    def get_user_by_id(self, user_id: int) -> dict | None:
        return self.db.fetch_one("users", user_id)


def hash_password(password: str) -> str:
    """Derive a salted hash so plain passwords are never stored."""
    import hashlib

    return hashlib.sha256(("salt:" + password).encode()).hexdigest()
