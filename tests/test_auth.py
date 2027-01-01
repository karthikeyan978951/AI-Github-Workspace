"""Tests for locally registered user accounts."""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

from backend import auth


class RegisteredUserTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patcher = patch.object(
            auth, "DB", os.path.join(self.temp_dir.name, "users.db")
        )
        self.db_patcher.start()
        auth.init_db()

    def tearDown(self):
        self.db_patcher.stop()
        self.temp_dir.cleanup()

    def test_registered_user_can_log_in_with_hashed_password(self):
        user = auth.register("NewUser", "secure-pass-123")

        self.assertEqual(user, {"username": "newuser", "role": "engineer"})
        with closing(sqlite3.connect(auth.DB)) as connection:
            stored_hash = connection.execute(
                "SELECT password_hash FROM users WHERE username = ?", ("newuser",)
            ).fetchone()[0]
        self.assertTrue(stored_hash.startswith("pbkdf2_sha256$"))
        self.assertNotEqual(stored_hash, "secure-pass-123")
        self.assertEqual(
            auth.authenticate("NEWUSER", "secure-pass-123")["role"], "engineer"
        )
        self.assertIsNone(auth.authenticate("newuser", "wrong-password"))

    def test_duplicate_demo_and_invalid_accounts_are_rejected(self):
        auth.register("newuser", "secure-pass-123")

        with self.assertRaises(auth.UserAlreadyExistsError):
            auth.register("NEWUSER", "another-secure-pass")
        with self.assertRaises(auth.UserAlreadyExistsError):
            auth.register("admin", "another-secure-pass")
        with self.assertRaises(ValueError):
            auth.register("ab", "secure-pass-123")
        with self.assertRaises(ValueError):
            auth.register("validuser", "short")


if __name__ == "__main__":
    unittest.main()
