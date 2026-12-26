from datetime import date, timedelta
from hashlib import sha256

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from auth import login_required
from database import get_db
from examples import create_examples
from overview import overview
from organization import COLORS, folder_tree


notes = Blueprint("notes", __name__)

SECTIONS = {
    "all": "Все заметки",
    "favorites": "Избранное",
    "recent": "Недавние",
    "trash": "Корзина",
}


def get_note(note_id):
    # ID из адреса недостаточно: документ должен принадлежать вошедшему.
    note = get_db().execute(
        """SELECT notes.*, folders.name AS folder,
                  strftime('%d.%m.%Y', notes.created_at, 'localtime') AS local_date
           FROM notes LEFT JOIN folders ON folders.id = notes.folder_id
           WHERE notes.id = ? AND notes.user_id = ?""",
        (note_id, g.user["id"]),
    ).fetchone()
    if note is None:
        abort(404)
    return note


def note_list(section, folder, tag, query, order):
    sql = """SELECT id, title, substr(body, 1, 150) AS preview, is_favorite, is_pinned, revision,
                    datetime(coalesce(deleted_at, updated_at), 'localtime') AS changed
             FROM notes WHERE user_id = ?"""
    params = [g.user["id"]]
    if section == "trash":
        sql += " AND deleted_at IS NOT NULL"
    else:
        sql += " AND deleted_at IS NULL"

    if section == "favorites":
        sql += " AND is_favorite = 1"
    if folder:
        sql += " AND folder_id = ?"
        params.append(folder)
    if tag:
        sql += " AND id IN (SELECT note_id FROM note_tags WHERE tag_id = ?)"
        params.append(tag)
    if query:
        sql += " AND instr(search_text, ?) > 0"
        params.append(query.casefold())

    if section == "recent":
        sql += " ORDER BY updated_at DESC, id DESC LIMIT 10"
    elif order == "old":
        sql += " ORDER BY coalesce(deleted_at, updated_at), id"
    else:
        sql += " ORDER BY coalesce(deleted_at, updated_at) DESC, id DESC"

    return get_db().execute(sql, params).fetchall()


def group_by_day(rows, section):
    groups = {}
    today = date.today()
    for row in rows:
        day = date.fromisoformat(row["changed"][:10])
        if row["is_pinned"] and section not in ("trash", "recent"):
            label = "Закреплённые"
        elif day == today:
            label = "Сегодня"
        elif day == today - timedelta(days=1):
            label = "Вчера"
        else:
            label = day.strftime("%d.%m.%Y")
        groups.setdefault(label, []).append(row)
    return groups


def related_notes(note_id):
    # Показываем ссылки в обе стороны. IN исключает повтор одного соседа.
    return get_db().execute(
        """SELECT id, title FROM notes
           WHERE user_id = ? AND deleted_at IS NULL AND id IN (
               SELECT target_id FROM note_links WHERE source_id = ?
               UNION
               SELECT source_id FROM note_links WHERE target_id = ?
           ) ORDER BY id""",
        (g.user["id"], note_id, note_id),
    ).fetchall()


@notes.get("/")
@login_required
def workspace():
    db = get_db()
    owner = (g.user["id"],)
    folders = folder_tree(db, g.user["id"])
    tags = db.execute("SELECT id, name, color FROM tags WHERE user_id = ? ORDER BY id", owner).fetchall()
    counts = db.execute(
        "SELECT count(*) AS total, count(deleted_at) AS removed FROM notes WHERE user_id = ?", owner
    ).fetchone()
    total = counts["total"] - counts["removed"]

    section = request.args.get("section", "all")
    if section == "overview":
        offset = request.args.get("offset", 0, type=int)
        if not 0 <= offset <= 1200:
            abort(404)
        return render_template(
            "workspace.html", stats=overview(db, g.user["id"], offset),
            section=section, folders=folders, tags=tags, colors=COLORS,
            total=total, removed=counts["removed"], filters={}, note=None,
        )
    if section not in SECTIONS:
        abort(404)
    folder = request.args.get("folder", type=int)
    tag = request.args.get("tag", type=int)
    query = request.args.get("q", "").strip()
    order = request.args.get("order", "new")
    filters = dict(section=section, folder=folder, tag=tag, q=query or None, order=order)
    rows = note_list(section, folder, tag, query, order)

    heading = SECTIONS[section]
    for item in folders:
        if item["id"] == folder:
            heading = item["name"]
    for item in tags:
        if item["id"] == tag:
            heading = "#" + item["name"]

    new = "new" in request.args
    selected = None if new else request.args.get("note", type=int)
    if selected and not any(row["id"] == selected for row in rows):
        abort(404)
    if section not in ("trash", "recent"):
        rows.sort(key=lambda row: row["is_pinned"], reverse=True)
    note = None
    links = []
    labels = []
    if rows and not new:
        note = get_note(selected or rows[0]["id"])
        links = related_notes(note["id"])
        labels = db.execute(
            """SELECT tags.id, tags.name FROM tags JOIN note_tags ON tags.id = note_tags.tag_id
               WHERE note_tags.note_id = ? AND tags.user_id = ?""",
            (note["id"], g.user["id"]),
        ).fetchall()

    editing = new or ("edit" in request.args and selected and not note["deleted_at"])
    choices = []
    if editing:
        choices = db.execute(
            """SELECT id, title, id IN (SELECT target_id FROM note_links
                                      WHERE source_id = ?) AS linked
               FROM notes WHERE user_id = ? AND deleted_at IS NULL AND id != ?
               ORDER BY title""",
            (selected, g.user["id"], selected or 0),
        ).fetchall()
    snapshot = None
    if section == "trash" and not (query or folder or tag):
        snapshot = trash_snapshot(db)
    return render_template(
        "workspace.html", removed=counts["removed"], snapshot=snapshot,
        groups=group_by_day(rows, section), colors=COLORS, note=note, links=links,
        labels=labels, heading=heading, folders=folders, tags=tags, total=total,
        filters=filters, section=section, selected=selected, new=new,
        editing=editing, choices=choices, has_notes=counts["total"] > 0,
    )


@notes.post("/notes/save")
@login_required
def save():
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").replace("\r\n", "\n")
    if not title and not body.strip():
        return "Введите заголовок или текст", 400, {"Content-Type": "text/plain; charset=utf-8"}
    if len(title) > 160 or len(body) > 50000:
        return "Слишком длинная заметка", 400, {"Content-Type": "text/plain; charset=utf-8"}

    user_id = g.user["id"]
    search_text = (title + "\n" + body).casefold()
    note_id = request.form.get("note_id", type=int)
    with get_db() as db:
        if note_id is None:
            result = db.execute(
                "INSERT INTO notes (user_id, title, body, search_text) VALUES (?, ?, ?, ?)",
                (user_id, title, body, search_text),
            )
            note_id = result.lastrowid
        else:
            note = get_note(note_id)
            revision = request.form.get("revision", type=int)
            # Устаревшая вкладка не должна затереть новую редакцию.
            result = db.execute(
                """UPDATE notes SET title = ?, body = ?, search_text = ?,
                          revision = revision + 1, updated_at = CURRENT_TIMESTAMP
                   WHERE id = ? AND user_id = ? AND revision = ? AND deleted_at IS NULL""",
                (title, body, search_text, note["id"], user_id, revision),
            )
            if result.rowcount == 0:
                return "Заметка изменилась в другой вкладке или удалена", 409
        folder = request.form.get("folder", type=int)
        if folder and not db.execute(
            "SELECT 1 FROM folders WHERE id = ? AND user_id = ?", (folder, user_id)
        ).fetchone():
            abort(404)
        db.execute("UPDATE notes SET folder_id = ? WHERE id = ?", (folder or None, note_id))
        db.execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
        for tag in set(request.form.getlist("tag", type=int)):
            if not db.execute("SELECT 1 FROM tags WHERE id = ? AND user_id = ?", (tag, user_id)).fetchone():
                abort(404)
            db.execute("INSERT INTO note_tags VALUES (?, ?, ?)", (user_id, note_id, tag))

        # Обновляем только исходящие ссылки. Ссылки из других заметок остаются.
        # Скрытые в корзине цели не видны в форме. Оставляем их до восстановления.
        db.execute(
            """DELETE FROM note_links WHERE source_id = ?
               AND target_id IN (SELECT id FROM notes WHERE user_id = ? AND deleted_at IS NULL)""",
            (note_id, user_id),
        )
        for target in set(request.form.getlist("link", type=int)):
            if target == note_id or get_note(target)["deleted_at"]:
                abort(400)
            db.execute("INSERT INTO note_links VALUES (?, ?, ?)", (user_id, note_id, target))
    return redirect(url_for("notes.workspace", note=note_id))


@notes.post("/notes/<int:note_id>/<action>")
@login_required
def change_note(note_id, action):
    note = get_note(note_id)
    updates = {
        "pin": "is_pinned = 1 - is_pinned",
        "favorite": "is_favorite = 1 - is_favorite",
        "trash": "deleted_at = CURRENT_TIMESTAMP, revision = revision + 1",
        "restore": "deleted_at = NULL, revision = revision + 1",
    }
    if action == "move":
        folder = request.form.get("folder", type=int)
        revision = request.form.get("revision", type=int)
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            if folder is not None and not db.execute(
                "SELECT id FROM folders WHERE id = ? AND user_id = ?", (folder, g.user["id"])
            ).fetchone():
                abort(404)
            result = db.execute(
                """UPDATE notes SET folder_id = ?, revision = revision + 1
                   WHERE id = ? AND user_id = ? AND revision = ? AND deleted_at IS NULL""",
                (folder, note_id, g.user["id"], revision),
            )
            if not result.rowcount:
                abort(409)
        return redirect(url_for("notes.workspace", note=note_id))
    if action not in updates:
        abort(404)
    if bool(note["deleted_at"]) != (action == "restore"):
        abort(409)
    with get_db() as db:
        # В запрос подставляется только готовое выражение из словаря выше.
        result = db.execute(
            "UPDATE notes SET " + updates[action] + " WHERE id = ? AND user_id = ? AND revision = ?",
            (note["id"], g.user["id"], note["revision"]),
        )
        if not result.rowcount:
            abort(409)
    if action == "trash":
        return redirect(url_for("notes.workspace"))
    return redirect(url_for("notes.workspace", note=note_id))


@notes.post("/examples")
@login_required
def examples():
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT id FROM notes WHERE user_id = ?", (g.user["id"],)).fetchone()
        if existing is None:
            create_examples(db, g.user["id"])
    return redirect(url_for("notes.workspace"))


def trash_snapshot(db):
    # Короткая метка состава корзины для проверки открытой ранее формы.
    rows = db.execute(
        """SELECT id, revision, deleted_at FROM notes
           WHERE user_id = ? AND deleted_at IS NOT NULL ORDER BY id""", (g.user["id"],)
    )
    state = [(row["id"], row["revision"], row["deleted_at"]) for row in rows]
    return sha256(str(state).encode()).hexdigest()


@notes.post("/trash/<action>")
@login_required
def manage_trash(action):
    owner = (g.user["id"],)
    if action not in ("delete", "empty", "restore"):
        abort(404)
    if action != "restore" and request.form.get("confirm") != "yes":
        abort(400)

    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        if action == "delete":
            result = db.execute(
                """DELETE FROM notes WHERE user_id = ? AND deleted_at IS NOT NULL
                   AND id = ? AND revision = ? AND deleted_at = ?""",
                (g.user["id"], request.form.get("note_id"), request.form.get("revision"),
                 request.form.get("deleted_at")),
            )
            if not result.rowcount:
                abort(409)
        elif request.form.get("snapshot") != trash_snapshot(db):
            flash("Состав корзины изменился. Проверьте список и повторите действие.")
        elif action == "restore":
            db.execute(
                """UPDATE notes SET deleted_at = NULL, revision = revision + 1
                   WHERE user_id = ? AND deleted_at IS NOT NULL""", owner
            )
            return redirect(url_for("notes.workspace"))
        else:
            db.execute("DELETE FROM notes WHERE user_id = ? AND deleted_at IS NOT NULL", owner)
    return redirect(url_for("notes.workspace", section="trash"))
