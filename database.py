import sqlite3
from pathlib import Path

from flask import current_app, g


def get_db():
    # g хранит соединение только на время текущего контекста Flask.
    if "db" not in g:
        db = sqlite3.connect(current_app.config["DATABASE"])
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        g.db = db

    return g.db


def close_db(error=None):
    # Flask вызывает эту функцию и после успешного запроса, и при ошибке.
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    path = current_app.config["DATABASE"]
    path.parent.mkdir(parents=True, exist_ok=True)
    db = get_db()
    version = db.execute("PRAGMA user_version").fetchone()[0]

    if version == 1:
        return
    if version != 0:
        raise RuntimeError(f"Неизвестная версия базы MindVault: {version}")

    # Не присваиваем версию MindVault чужой или старой базе с таблицами.
    existing = db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchone()
    if existing is not None:
        raise RuntimeError("В базе уже есть таблицы без версии. Проверьте путь к файлу.")

    schema = Path(__file__).with_name("schema.sql")
    db.executescript(schema.read_text(encoding="utf-8"))
