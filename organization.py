"""Папки и теги одного владельца."""

from flask import Blueprint, abort, flash, g, redirect, request, url_for

from auth import login_required
from database import get_db


organization = Blueprint("organization", __name__)
COLORS = {"mint": "Мятный", "blue": "Синий", "gold": "Янтарный", "purple": "Сиреневый"}


def folder_tree(db, owner):
    rows = db.execute(
        "SELECT id, name, parent_id FROM folders WHERE user_id = ? ORDER BY id", (owner,)
    )
    children = {}
    for row in rows:
        children.setdefault(row["parent_id"], []).append(row)

    # Сначала выводим родителя, сразу под ним — его подпапки.
    ordered = []

    def visit(parent, path, depth):
        for row in children.get(parent, []):
            full_name = path + row["name"]
            ordered.append(dict(row, path=full_name, depth=depth))
            visit(row["id"], full_name + " / ", depth + 1)

    visit(None, "", 0)
    return ordered


def folder_error(folders, item_id, parent, name):
    parents = {item["id"]: item["parent_id"] for item in folders}
    # Поднимаемся от выбранного места до корня. Если встречаем саму
    # перемещаемую папку, новое расположение замкнёт дерево в цикл.
    current = parent
    while current is not None:
        if current not in parents:
            abort(404)
        if current == item_id:
            return "Папку нельзя поместить в себя или в её подпапку"
        current = parents[current]

    for item in folders:
        if item["id"] != item_id and item["parent_id"] == parent:
            if item["name"].casefold() == name.casefold():
                return "В этом разделе уже есть папка с таким названием"
    return None


def save_folder(db, owner, item_id, name):
    parent = request.form.get("parent", type=int)
    error = folder_error(folder_tree(db, owner), item_id, parent, name)
    if error:
        return error
    if item_id is None:
        db.execute("INSERT INTO folders (user_id, name, parent_id) VALUES (?, ?, ?)",
                   (owner, name, parent))
    else:
        db.execute("UPDATE folders SET name = ?, parent_id = ? WHERE id = ? AND user_id = ?",
                   (name, parent, item_id, owner))


def save_tag(db, owner, item_id, name):
    color = request.form.get("color", "mint")
    if color not in COLORS:
        abort(400)
    existing = db.execute(
        "SELECT id FROM tags WHERE user_id = ? AND name_key = ?", (owner, name.casefold())
    ).fetchone()
    if existing and existing["id"] != item_id:
        return "Тег с таким названием уже есть"
    if item_id is None:
        db.execute("INSERT INTO tags (user_id, name, name_key, color) VALUES (?, ?, ?, ?)",
                   (owner, name, name.casefold(), color))
    else:
        db.execute("UPDATE tags SET name = ?, name_key = ?, color = ? WHERE id = ? AND user_id = ?",
                   (name, name.casefold(), color, item_id, owner))


def remove_item(db, owner, kind, item_id):
    if kind == "folder":
        db.execute(
            """UPDATE notes SET folder_id = NULL, revision = revision + 1
               WHERE user_id = ? AND folder_id = ?""", (owner, item_id)
        )
        db.execute("UPDATE folders SET parent_id = NULL WHERE user_id = ? AND parent_id = ?",
                   (owner, item_id))
        db.execute("DELETE FROM folders WHERE user_id = ? AND id = ?", (owner, item_id))
    else:
        # Связи из note_tags удалит SQLite. Тексты заметок останутся.
        db.execute(
            """UPDATE notes SET revision = revision + 1 WHERE user_id = ?
               AND id IN (SELECT note_id FROM note_tags WHERE tag_id = ?)""", (owner, item_id)
        )
        db.execute("DELETE FROM tags WHERE user_id = ? AND id = ?", (owner, item_id))


@organization.post("/organize/<kind>")
@organization.post("/organize/<kind>/<int:item_id>")
@login_required
def organize(kind, item_id=None):
    if kind not in ("folder", "tag"):
        abort(404)
    owner = g.user["id"]
    name = request.form.get("name", "").strip()
    with get_db() as db:
        # Проверяем дерево и меняем его в одной транзакции.
        db.execute("BEGIN IMMEDIATE")
        if item_id is not None:
            table = "folders" if kind == "folder" else "tags"
            item = db.execute(f"SELECT id FROM {table} WHERE id = ? AND user_id = ?",
                              (item_id, owner)).fetchone()
            if item is None:
                abort(404)
        if request.form.get("action") == "delete":
            if item_id is None:
                abort(400)
            remove_item(db, owner, kind, item_id)
        else:
            if not 1 <= len(name) <= 48:
                abort(400)
            if kind == "folder":
                error = save_folder(db, owner, item_id, name)
            else:
                error = save_tag(db, owner, item_id, name)
            if error:
                flash(error)
    return redirect(url_for("notes.workspace"))
