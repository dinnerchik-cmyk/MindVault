import unicodedata
from functools import wraps

from flask import Blueprint, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db


# Blueprint объединяет маршруты аккаунта в одном файле.
auth = Blueprint("auth", __name__)


@auth.before_app_request
def load_user():
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None and request.endpoint != "static":
        g.user = get_db().execute(
            "SELECT id, login FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if g.user is None:
            session.clear()


def login_required(view):
    """Проверяем вход до выполнения закрытой страницы."""
    @wraps(view)
    def protected_view(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return protected_view


@auth.get("/account")
@login_required
def account():
    return render_template("account.html")


def start_session(user_id):
    # Не переносим данные предыдущей сессии в новую.
    session.clear()
    session["user_id"] = user_id
    return redirect(url_for("notes.workspace"))


def read_login():
    # Сохраняем исходный регистр для отображения. Для поиска используем casefold().
    login = request.form.get("login", "").strip()
    return unicodedata.normalize("NFC", login)


def registration_error(login, password, confirmation):
    if not 3 <= len(login) <= 32:
        return "Логин должен содержать от 3 до 32 символов"
    for char in login:
        if not char.isalnum() and char not in "_-":
            return "В логине допустимы только буквы, цифры, дефис и подчёркивание"
    if not 8 <= len(password) <= 128 or not password.strip():
        return "Введите пароль от 8 до 128 символов, состоящий не только из пробелов"
    if password != confirmation:
        return "Пароли не совпадают"
    return None


@auth.route("/register", methods=["GET", "POST"])
def register():
    if g.user is not None:
        return redirect(url_for("notes.workspace"))

    login = read_login()
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        confirmation = request.form.get("confirmation", "")
        error = registration_error(login, password, confirmation)
        if error is None:
            # При совпадении login_key SQLite пропустит вставку даже при двух
            # одновременных запросах. Остальные ошибки базы не скрываем.
            with get_db() as db:
                result = db.execute(
                    "INSERT INTO users (login, login_key, password_hash) VALUES (?, ?, ?) "
                    "ON CONFLICT(login_key) DO NOTHING",
                    (login, login.casefold(), generate_password_hash(password)),
                )
            if result.rowcount == 1:
                return start_session(result.lastrowid)
            error = "Этот логин уже занят. Выберите другой"

    return render_template("auth.html", register=True, login=login, error=error)


@auth.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("notes.workspace"))

    login_name = read_login()
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT id, password_hash FROM users WHERE login_key = ?",
            (login_name.casefold(),),
        ).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            return start_session(user["id"])
        error = "Неверный логин или пароль"

    return render_template("auth.html", register=False, login=login_name, error=error)


@auth.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
