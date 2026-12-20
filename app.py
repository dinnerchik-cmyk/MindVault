from pathlib import Path

from flask import Flask, render_template

from database import close_db, get_db, init_db


# Короткие подписи для учебной страницы. Данные пользователей на неё не выводим.
TABLE_NAMES = {
    "users": "Пользователи",
    "folders": "Папки",
    "notes": "Заметки",
    "tags": "Теги",
    "note_tags": "Теги заметок",
    "note_links": "Связи между заметками",
}


def index():
    db = get_db()
    tables = []
    for name, title in TABLE_NAMES.items():
        # SQLite возвращает описание полей, даже если в таблице ещё нет записей.
        columns = db.execute(
            "SELECT name, type, pk FROM pragma_table_info(?) ORDER BY cid",
            (name,),
        ).fetchall()
        tables.append({"name": name, "title": title, "columns": columns})

    return render_template("index.html", tables=tables)


def create_app(database_path=None):
    app = Flask(__name__)
    # В тестах можно передать путь к отдельной, временной базе.
    if database_path is None:
        database_path = Path(app.instance_path) / "mindvault.db"

    app.config["DATABASE"] = Path(database_path)
    app.teardown_appcontext(close_db)
    app.add_url_rule("/", view_func=index)

    # При запуске ещё нет запроса, поэтому создаём контекст приложения сами.
    with app.app_context():
        init_db()

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(host="127.0.0.1", port=5050)
