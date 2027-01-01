"""Local user authentication and JWT token handling."""
import hashlib
import hmac
import os
import re
import sqlite3
import secrets
import time
from contextlib import closing
import jwt

# Demo secret. In production this comes from an environment variable or vault.
SECRET = os.environ.get("JWT_SECRET", "privatedocs-demo-secret-key-change-me-in-production")
ALGO = "HS256"
TOKEN_HOURS = 8
DB = os.path.join(os.path.dirname(os.path.dirname(__file__)), "audit.db")
PASSWORD_ITERATIONS = 600_000
REGISTERED_ROLE = "engineer"


class UserAlreadyExistsError(Exception):
    """Raised when a username is already in use."""


def _hash(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()


# Demo users only. Passwords: admin123, eng123, fin123
USERS = {
    "admin":    {"password_hash": _hash("admin123"), "role": "admin"},
    "engineer": {"password_hash": _hash("eng123"),   "role": "engineer"},
    "finance":  {"password_hash": _hash("fin123"),   "role": "finance"},
}


def init_db() -> None:
    with closing(sqlite3.connect(DB)) as connection:
        with connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS users (
                       username TEXT PRIMARY KEY COLLATE NOCASE,
                       password_hash TEXT NOT NULL,
                       role TEXT NOT NULL)"""
            )


def _password_hash(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), PASSWORD_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash.startswith("pbkdf2_sha256$"):
        return hmac.compare_digest(stored_hash, _hash(password))
    try:
        _, iterations, salt, expected = stored_hash.split("$")
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), int(iterations)
        ).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def register(username: str, password: str) -> dict:
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,31}", username):
        raise ValueError(
            "Username must be 3-32 characters and contain only letters, numbers, '.', '_' or '-'."
        )
    if username in USERS:
        raise UserAlreadyExistsError("That username is already registered.")
    if not 8 <= len(password) <= 128:
        raise ValueError("Password must be between 8 and 128 characters.")

    try:
        with closing(sqlite3.connect(DB)) as connection:
            with connection:
                connection.execute(
                    "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                    (username, _password_hash(password), REGISTERED_ROLE),
                )
    except sqlite3.IntegrityError as error:
        raise UserAlreadyExistsError("That username is already registered.") from error
    return {"username": username, "role": REGISTERED_ROLE}


def authenticate(username: str, password: str):
    username = username.strip().lower()
    user = USERS.get(username)
    if user:
        if _verify_password(password, user["password_hash"]):
            return user
        return None

    with closing(sqlite3.connect(DB)) as connection:
        row = connection.execute(
            "SELECT password_hash, role FROM users WHERE username = ?", (username,)
        ).fetchone()
    if row and _verify_password(password, row[0]):
        return {"password_hash": row[0], "role": row[1]}
    return None


def create_token(username: str, role: str) -> str:
    payload = {"sub": username, "role": role, "exp": int(time.time()) + TOKEN_HOURS * 3600}
    return jwt.encode(payload, SECRET, algorithm=ALGO)


def decode_token(token: str):
    """Return {'username':..., 'role':...} or None if invalid or expired."""
    try:
        p = jwt.decode(token, SECRET, algorithms=[ALGO])
        return {"username": p["sub"], "role": p["role"]}
    except jwt.PyJWTError:
        return None
