import secrets
from pathlib import Path

from flask import Flask, render_template, request
from flask_wtf.csrf import CSRFError, CSRFProtect

from auth import auth, login_required
from database import close_db, get_db, init_db
from notes import notes
from organization import organization


# Короткие подписи для учебной страницы. Данные пользователей на неё не выводим.
TABLE_NAMES = {
    "users": "Пользователи",
    "folders": "Папки",
    "notes": "Заметки",
    "tags": "Теги",
    "note_tags": "Теги заметок",
    "note_links": "Связи между заметками",
}


@login_required
def schema():
    db = get_db()
    tables = []
    for name, title in TABLE_NAMES.items():
        # SQLite возвращает описание полей, даже если в таблице ещё нет записей.
        columns = db.execute(
            "SELECT name, type, pk FROM pragma_table_info(?) ORDER BY cid",
            (name,),
        ).fetchall()
        tables.append({"name": name, "title": title, "columns": columns})

    return render_template("schema.html", tables=tables)


def load_secret(folder):
    # Подпись cookie должна оставаться действительной после перезапуска.
    path = folder / "secret.key"
    if not path.exists():
        path.write_bytes(secrets.token_bytes(32))
    return path.read_bytes()


def create_app(database_path=None):
    app = Flask(__name__)
    # В тестах можно передать путь к отдельной, временной базе.
    if database_path is None:
        database_path = Path(app.instance_path) / "mindvault.db"

    app.config["DATABASE"] = Path(database_path)
    app.teardown_appcontext(close_db)

    # При запуске ещё нет запроса, поэтому создаём контекст приложения сами.
    with app.app_context():
        init_db()

    app.config["SECRET_KEY"] = load_secret(app.config["DATABASE"].parent)
    app.config["SESSION_COOKIE_NAME"] = "mindvault_session"
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 60  # Повторно используем иконки при переходах.
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024  # Текстовые формы без вложений.
    CSRFProtect(app)
    app.register_blueprint(auth)
    app.register_blueprint(notes)
    app.register_blueprint(organization)
    app.add_url_rule("/schema", view_func=schema)

    @app.errorhandler(CSRFError)
    def expired_form(error):
        return render_template("expired.html"), 400

    @app.after_request
    def prevent_page_cache(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(host="127.0.0.1", port=5050)
