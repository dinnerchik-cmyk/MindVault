import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database import get_db


class MindVaultTests(unittest.TestCase):
    def setUp(self):
        # У каждого теста свой каталог. Настоящая база сайта не используется.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "instance" / "test.db"
        self.app = create_app(self.path)
        self.app.testing = True

    def test_schema(self):
        self.assertTrue(self.path.is_file())
        with self.app.app_context():
            db = get_db()
            rows = db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            tables = {row["name"] for row in rows}
            expected = {"users", "folders", "notes", "tags", "note_tags", "note_links"}
            self.assertEqual(tables, expected)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_restart_keeps_data_private(self):
        with self.app.app_context():
            db = get_db()
            db.execute("INSERT INTO users (login, login_key, password_hash) VALUES (?, ?, ?)",
                       ("Читатель", "читатель", "test_hash"))
            db.commit()

        restarted = create_app(self.path)
        with restarted.app_context():
            user = get_db().execute("SELECT login FROM users").fetchone()
            self.assertEqual(user["login"], "Читатель")

        client = restarted.test_client()
        with client.session_transaction() as session:
            session["user_id"] = 1
        response = client.get("/schema")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Заметки", page)
        self.assertIn("folder_id", page)
        self.assertNotIn("Читатель", page)
        self.assertNotIn("test_hash", page)
        self.assertEqual(client.post("/schema").status_code, 405)
        with client.get("/static/css/style.css") as css:
            self.assertEqual(css.status_code, 200)

    def test_connection_lifetime(self):
        with self.app.app_context():
            db = get_db()
            self.assertIs(db, get_db())
        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute("SELECT 1")

    def test_note_relationships(self):
        with self.app.app_context():
            db = get_db()
            db.executescript("""
                INSERT INTO users (id, login, login_key, password_hash)
                    VALUES (1, 'A', 'a', 'test'), (2, 'B', 'b', 'test');
                INSERT INTO folders (id, user_id, name) VALUES (10, 1, 'Учёба');
                INSERT INTO notes (id, user_id) VALUES (11, 1), (12, 1), (13, 2);
                INSERT INTO tags (id, user_id, name, name_key) VALUES (20, 1, 'Код', 'код');
                INSERT INTO note_links VALUES (1, 11, 12);
                INSERT INTO note_tags VALUES (1, 11, 20);
            """)
            invalid_changes = [
                "UPDATE notes SET folder_id = 10 WHERE id = 13",
                "INSERT INTO note_tags VALUES (2, 13, 20)",
                "INSERT INTO note_links VALUES (1, 11, 13)",
                "INSERT INTO note_links VALUES (1, 11, 11)",
                "INSERT INTO note_links VALUES (1, 11, 12)",
                "INSERT INTO note_tags VALUES (1, 11, 20)",
            ]
            for sql in invalid_changes:
                with self.subTest(sql=sql):
                    with self.assertRaises(sqlite3.IntegrityError):
                        db.execute(sql)

            db.execute("DELETE FROM notes WHERE id = 11")
            self.assertIsNone(db.execute("SELECT * FROM note_links").fetchone())
            self.assertIsNone(db.execute("SELECT * FROM note_tags").fetchone())
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_unknown_database_is_not_overwritten(self):
        with self.app.app_context():
            get_db().execute("PRAGMA user_version = 99")
        with self.assertRaisesRegex(RuntimeError, "Неизвестная версия"):
            create_app(self.path)
