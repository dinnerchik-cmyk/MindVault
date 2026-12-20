import re
import tempfile
import unittest
from pathlib import Path

from werkzeug.security import check_password_hash

from app import create_app
from database import get_db


class AuthTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "account.db"
        self.app = create_app(self.path)
        self.app.testing = True
        self.client = self.app.test_client()

    def token(self, page):
        # Берём токен из HTML, как при отправке настоящей формы.
        html = self.client.get(page).get_data(as_text=True)
        return re.search('name="csrf_token" value="([^"]+)"', html).group(1)

    def register(self, login="Лиса", password="тестовый-пароль", confirmation=None):
        return self.client.post("/register", data={
            "csrf_token": self.token("/register"),
            "login": login,
            "password": password,
            "confirmation": password if confirmation is None else confirmation,
        })

    def sign_in(self, login, password):
        return self.client.post("/login", data={
            "csrf_token": self.token("/login"),
            "login": login,
            "password": password,
        })

    def logout(self):
        return self.client.post("/logout", data={"csrf_token": self.token("/")})

    def test_guest_and_logout(self):
        for page in ["/", "/schema"]:
            self.assertEqual(self.client.get(page).location, "/login")
        self.assertEqual(self.register().location, "/")
        self.assertEqual(self.client.get("/login").location, "/")
        self.assertEqual(self.client.get("/register").location, "/")
        self.assertEqual(self.client.get("/logout").status_code, 405)
        self.assertEqual(self.client.get("/schema").status_code, 200)
        self.assertEqual(self.logout().location, "/login")
        self.assertEqual(self.client.get("/").location, "/login")

    def test_login_and_hash(self):
        self.register("  Лиса  ")
        with self.app.app_context():
            row = get_db().execute("SELECT * FROM users").fetchone()
            self.assertEqual(row["login"], "Лиса")
            self.assertEqual(row["login_key"], "лиса")
            self.assertNotEqual(row["password_hash"], "тестовый-пароль")
            self.assertTrue(check_password_hash(row["password_hash"], "тестовый-пароль"))
        self.logout()
        result = self.sign_in(" ЛИСА ", "тестовый-пароль")
        self.assertEqual(result.location, "/")
        page = self.client.get("/")
        self.assertIn("Лиса", page.get_data(as_text=True))
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertIn("HttpOnly", result.headers["Set-Cookie"])
        self.assertIn("SameSite=Lax", result.headers["Set-Cookie"])

    def test_duplicate_login(self):
        self.register()
        self.logout()
        response = self.register("ЛИСА", "другой-пароль")
        self.assertIn("уже занят", response.get_data(as_text=True))
        self.assertEqual(self.client.get("/").location, "/login")
        self.assertEqual(self.sign_in("лиса", "тестовый-пароль").location, "/")

    def test_invalid_registration(self):
        for login in ["", "я", "x" * 33, "два слова", "<script>"]:
            with self.subTest(login=login):
                self.assertEqual(self.register(login).status_code, 200)
        for password in ["", "short", " " * 8, "a" * 129]:
            self.assertEqual(self.register(password=password).status_code, 200)
        response = self.register(confirmation="не совпадает").get_data(as_text=True)
        self.assertIn("Пароли не совпадают", response)
        self.assertNotIn("тестовый-пароль", response)
        with self.app.app_context():
            self.assertIsNone(get_db().execute("SELECT id FROM users").fetchone())

    def test_wrong_credentials(self):
        self.register()
        self.logout()
        for login in ["лиса", "нет_пользователя"]:
            response = self.sign_in(login, "другой пароль")
            self.assertIn("Неверный логин или пароль", response.get_data(as_text=True))
            self.assertEqual(self.client.get("/").location, "/login")

    def test_csrf_required(self):
        for path in ["/register", "/login", "/logout"]:
            self.assertEqual(self.client.post(path).status_code, 400)
        old_token = self.token("/login")
        self.register()
        result = self.client.post("/logout", data={"csrf_token": old_token})
        self.assertEqual(result.status_code, 400)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_two_browsers_and_deleted_user(self):
        self.register()
        first = self.client
        self.client = self.app.test_client()
        self.register("Волк")
        self.assertIn("Волк", self.client.get("/").get_data(as_text=True))
        self.assertIn("Лиса", first.get("/").get_data(as_text=True))
        with self.app.app_context():
            with get_db() as db:
                db.execute("DELETE FROM users WHERE login = ?", ("Лиса",))
        self.assertEqual(first.get("/").location, "/login")
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_restart(self):
        self.register()
        restarted = create_app(self.path)
        self.assertEqual(self.app.secret_key, restarted.secret_key)
        self.client = restarted.test_client()
        self.assertEqual(self.sign_in("Лиса", "тестовый-пароль").location, "/")
