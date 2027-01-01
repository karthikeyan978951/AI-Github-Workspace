"""SQLite audit log: who did what, and when."""
import sqlite3
from datetime import datetime

DB = "audit.db"


def _conn():
    return sqlite3.connect(DB)


def init_db():
    with _conn() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS audit (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   timestamp TEXT, username TEXT, role TEXT,
                   action TEXT, question TEXT, files_accessed TEXT)"""
        )


def log(username: str, role: str, action: str, question: str, files: list[str]):
    with _conn() as c:
        c.execute(
            "INSERT INTO audit (timestamp, username, role, action, question, files_accessed) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), username, role,
             action, question, ", ".join(files)),
        )


def get_logs(limit: int = 200) -> list[dict]:
    with _conn() as c:
        c.row_factory = sqlite3.Row
        rows = c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
