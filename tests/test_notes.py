import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database import get_db


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = create_app(Path(folder.name) / "notes.db")
        self.app.testing = True
        self.client = self.app.test_client()
        with self.app.app_context():
            with get_db() as db:
                db.executemany(
                    "INSERT INTO users (login, login_key, password_hash) VALUES (?, ?, ?)",
                    [("Анна", "анна", "test"), ("Олег", "олег", "test")],
                )
        self.as_user(1)

    def as_user(self, user_id):
        with self.client.session_transaction() as session:
            session.clear()
            session["user_id"] = user_id
        form = self.page("/?new=1")
        self.token = re.search('name="csrf_token" value="([^"]+)"', form).group(1)

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def post(self, url, **data):
        return self.client.post(url, data={"csrf_token": self.token, **data})

    def test_create_edit_and_search(self):
        self.assertIn("Первая заметка", self.page("/"))
        self.assertEqual(self.post("/notes/save", body="  ").status_code, 400)
        result = self.post("/notes/save", body="Пример <script>1</script>")
        page = self.page(result.location)
        self.assertIn("Без названия", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>1", page)
        self.post("/notes/save", note_id=1, revision=1, title="Физика", body="Задача 15%")
        self.assertIn("Задача 15%", self.page("/?q=фИЗИКА"))
        self.assertIn("Физика", self.page("/?q=%25"))
        self.assertNotIn('class="entry ', self.page("/?q=Пример"))

    def test_conflict_does_not_overwrite(self):
        self.post("/notes/save", title="Первая")
        self.post("/notes/save", note_id=1, revision=1, title="Вторая")
        stale = self.post("/notes/save", note_id=1, revision=1, title="Поздняя")
        self.assertEqual(stale.status_code, 409)
        self.assertIn("Вторая", self.page("/"))
        self.assertNotIn("Поздняя", self.page("/"))

    def test_foreign_notes_and_rollback(self):
        self.post("/notes/save", title="Личная")
        self.post("/organize/folder", name="Проект")
        self.post("/organize/tag", name="Важно")
        self.as_user(2)
        self.assertNotIn("Личная", self.page("/"))
        self.assertEqual(self.client.get("/?note=1").status_code, 404)
        for action in ["favorite", "trash", "restore"]:
            self.assertEqual(self.post("/notes/1/" + action).status_code, 404)
        self.assertEqual(self.post("/notes/save", note_id=1, revision=1, title="X").status_code, 404)
        for label in ["folder", "tag", "link"]:
            result = self.post("/notes/save", title="Чужая связь", **{label: 1})
            self.assertEqual(result.status_code, 404)
        self.assertNotIn("Чужая связь", self.page("/"))
        self.as_user(1)
        self.assertIn("Личная", self.page("/"))

    def test_organize_and_restore(self):
        self.post("/organize/folder", name="Школа")
        self.post("/organize/tag", name="Урок")
        self.post("/notes/save", title="Цель")
        self.post("/notes/save", title="Конспект", folder=1, tag=1, link=1)
        for url in ["/?folder=1", "/?tag=1", "/?note=1"]:
            self.assertIn("Конспект", self.page(url))
        self.assertIn('class="network"', self.page("/?note=1"))
        self.post("/notes/2/favorite")
        self.assertIn("Конспект", self.page("/?section=favorites"))
        self.post("/notes/2/trash")
        self.assertNotIn("Конспект", self.page("/"))
        self.assertIn("Конспект", self.page("/?section=trash"))
        self.assertEqual(self.post("/notes/save", note_id=2, revision=1, body="x").status_code, 409)
        self.post("/notes/2/restore")
        self.assertIn('class="network"', self.page("/?note=1"))

    def test_edit_while_link_target_in_trash(self):
        self.post("/notes/save", title="Цель")
        self.post("/notes/save", title="Автор", link=1)
        self.post("/notes/1/trash")
        self.post("/notes/save", note_id=2, revision=1, title="Новый текст")
        self.post("/notes/1/restore")
        self.assertIn('class="network"', self.page("/?note=2"))
        stale = self.post("/notes/save", note_id=1, revision=1, title="Старая вкладка")
        self.assertEqual(stale.status_code, 409)

    def test_examples_reuse_existing_names(self):
        self.post("/organize/folder", name="учёба")
        self.post("/organize/tag", name="Идеи")
        self.post("/examples")
        with self.app.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT count(*) FROM folders").fetchone()[0], 5)
            self.assertEqual(db.execute("SELECT count(*) FROM tags").fetchone()[0], 4)
            self.assertEqual(db.execute("SELECT count(*) FROM notes").fetchone()[0], 9)

    def test_examples_are_optional(self):
        self.post("/examples")
        self.post("/examples")
        self.assertIn("Метод второго мозга", self.page("/"))
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT count(*) FROM notes").fetchone()[0], 9)
        self.as_user(2)
        self.assertNotIn("Метод второго мозга", self.page("/"))

    def test_forms_require_csrf(self):
        for url in ["/notes/save", "/notes/1/trash", "/examples", "/organize/tag"]:
            self.assertEqual(self.client.post(url).status_code, 400)

    def test_move_tree_and_reject_cycles(self):
        self.post("/organize/folder", name="Учёба")
        self.post("/organize/folder", name="Физика", parent=1)
        self.post("/organize/folder", name="Оптика", parent=2)
        self.post("/organize/folder/1", name="Учёба", parent=3)
        html = self.page("/")
        self.assertIn("Папку нельзя", html)
        self.assertIn("Учёба / Физика / Оптика", html)
        self.post("/organize/folder/3", name="Свет", parent=1)
        self.assertIn("Учёба / Свет", self.page("/"))

    def test_folder_removal_keeps_documents(self):
        self.post("/organize/folder", name="Учёба")
        self.post("/organize/folder", name="Физика", parent=1)
        self.post("/notes/save", title="Свет", folder=1)
        self.post("/notes/save", title="Цвет", folder=2)
        self.post("/organize/folder/1", action="delete")
        with self.app.app_context():
            db = get_db()
            self.assertIsNone(db.execute("SELECT parent_id FROM folders WHERE id=2").fetchone()[0])
            self.assertIsNone(db.execute("SELECT folder_id FROM notes WHERE id=1").fetchone()[0])
            self.assertEqual(db.execute("SELECT folder_id FROM notes WHERE id=2").fetchone()[0], 2)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_tag_edit_and_combined_filters(self):
        self.post("/organize/tag", name="Книги", color="blue")
        self.post("/organize/folder", name="Школа")
        self.post("/notes/save", title="Алгебра", body="Сумма", folder=1, tag=1)
        self.post("/notes/save", title="Физика", body="Сумма", tag=1)
        self.post("/organize/tag/1", name="Читать", color="purple")
        html = self.page("/?tag=1&folder=1&q=сумма")
        self.assertIn("Алгебра", html)
        self.assertIn("dot purple", html)
        self.assertNotIn("Физика", html)
        self.post("/organize/tag", name="ЧИТАТЬ")
        self.assertIn("уже есть", self.page("/"))
        self.post("/organize/tag/1", action="delete")
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT count(*) FROM notes").fetchone()[0], 2)
            self.assertIsNone(get_db().execute("SELECT 1 FROM note_tags").fetchone())

    def test_move_and_pin(self):
        self.post("/organize/folder", name="Работа")
        self.post("/notes/save", title="Старшая")
        self.post("/notes/save", title="Младшая")
        self.post("/notes/1/move", folder=1, revision=1)
        self.assertIn("Старшая", self.page("/?folder=1"))
        self.assertEqual(self.post("/notes/1/move", revision=1).status_code, 409)
        self.post("/notes/1/pin")
        page = self.page("/")
        self.assertLess(page.index("Закреплённые"), page.index("Сегодня"))
        self.post("/notes/1/pin")
        self.assertNotIn("Закреплённые", self.page("/"))

    def test_organize_enforces_owner(self):
        self.post("/organize/folder", name="Папка")
        self.post("/organize/tag", name="Тег")
        self.as_user(2)
        for kind in ["folder", "tag"]:
            url = "/organize/" + kind + "/1"
            self.assertEqual(self.post(url, name="Другое").status_code, 404)
            self.assertEqual(self.post(url, action="delete").status_code, 404)
            self.assertEqual(self.client.post(url).status_code, 400)
        self.assertEqual(self.post("/organize/folder", name="Новая", parent=1).status_code, 404)
        self.post("/notes/save", title="Запись")
        self.assertEqual(self.post("/notes/1/move", folder=1, revision=1).status_code, 404)

    def snapshot(self):
        page = self.page("/?section=trash")
        return re.search('name="snapshot" value="([^"]+)"', page).group(1)

    def test_bulk_restore_and_overview(self):
        self.post("/organize/folder", name="Книги")
        self.post("/organize/tag", name="Тема")
        self.post("/notes/save", title="А", body="два слова")
        self.post("/notes/save", title="Б", body="три\nещё слова", link=1)
        self.post("/notes/1/trash")
        page = self.page("/?section=overview")
        self.assertIn("Слов</dt><dd>3", page)
        self.assertIn("Связей</dt><dd>0", page)
        self.assertIn("Папок</dt><dd>1", page)
        self.assertIn("Тегов</dt><dd>1", page)
        self.post("/notes/2/trash")
        self.post("/trash/restore", snapshot=self.snapshot())
        page = self.page("/?section=overview")
        self.assertIn("Слов</dt><dd>5", page)
        self.assertIn("Связей</dt><dd>1", page)
        self.assertIn("Создано за месяц · 2", page)
        self.assertIn("Создано за месяц · 0", self.page("/?section=overview&offset=1"))
        self.as_user(2)
        self.assertIn("Слов</dt><dd>0", self.page("/?section=overview"))

    def test_empty_trash_requires_current_confirmation(self):
        self.post("/notes/save", title="Один")
        self.post("/notes/save", title="Два")
        self.post("/notes/1/trash")
        old = self.snapshot()
        self.assertEqual(self.post("/trash/empty", snapshot=old).status_code, 400)
        self.post("/notes/2/trash")
        self.post("/trash/empty", snapshot=old, confirm="yes")
        self.assertIn("Один", self.page("/?section=trash"))
        self.as_user(2)
        self.post("/notes/save", title="Чужая")
        self.post("/notes/3/trash")
        self.as_user(1)
        self.post("/notes/save", title="Осталась")
        self.post("/trash/empty", snapshot=self.snapshot(), confirm="yes")
        self.assertIn("Корзина пуста", self.page("/?section=trash"))
        self.assertIn("Осталась", self.page("/"))
        self.as_user(2)
        self.assertIn("Чужая", self.page("/?section=trash"))

    def test_permanent_delete(self):
        self.post("/notes/save", title="Удалить")
        self.post("/notes/save", title="Ссылка", link=1)
        self.post("/notes/1/trash")
        page = self.page("/?section=trash")
        stamp = re.search('name="deleted_at" value="([^"]+)"', page).group(1)
        data = dict(note_id=1, revision=2, deleted_at=stamp)
        self.assertEqual(self.post("/trash/delete", **data).status_code, 400)
        self.as_user(2)
        self.assertEqual(self.post("/trash/delete", confirm="yes", **data).status_code, 409)
        self.as_user(1)
        self.assertEqual(self.post("/trash/delete", confirm="yes", **data).status_code, 302)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT count(*) FROM note_links").fetchone()[0], 0)
        self.assertEqual(self.post("/notes/1/restore").status_code, 404)
