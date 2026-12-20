-- Схема создаётся целиком или не создаётся вовсе.
BEGIN;

CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    login TEXT NOT NULL,
    login_key TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    theme TEXT NOT NULL DEFAULT 'system'
        CHECK (theme IN ('system', 'graphite', 'paper'))
);

-- Пара (user_id, id) позволяет проверить, что родитель принадлежит тому же человеку.
CREATE TABLE folders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    parent_id INTEGER,
    name TEXT NOT NULL,
    UNIQUE (user_id, id),
    CHECK (parent_id != id),
    FOREIGN KEY (user_id, parent_id) REFERENCES folders(user_id, id)
);

CREATE TABLE notes (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    folder_id INTEGER,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    search_text TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    deleted_at TEXT,
    is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1)),
    is_pinned INTEGER NOT NULL DEFAULT 0 CHECK (is_pinned IN (0, 1)),
    UNIQUE (user_id, id),
    FOREIGN KEY (user_id, folder_id) REFERENCES folders(user_id, id)
);

CREATE TABLE tags (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    color TEXT,
    UNIQUE (user_id, name_key),
    UNIQUE (user_id, id)
);

-- Один тег можно добавить к разным заметкам. Повтор одной пары запрещён.
CREATE TABLE note_tags (
    user_id INTEGER NOT NULL,
    note_id INTEGER NOT NULL,
    tag_id INTEGER NOT NULL,
    PRIMARY KEY (note_id, tag_id),
    FOREIGN KEY (user_id, note_id) REFERENCES notes(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, tag_id) REFERENCES tags(user_id, id) ON DELETE CASCADE
);

-- Направление связи важно: из какой заметки перешли и в какую попали.
CREATE TABLE note_links (
    user_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    PRIMARY KEY (source_id, target_id),
    CHECK (source_id != target_id),
    FOREIGN KEY (user_id, source_id) REFERENCES notes(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, target_id) REFERENCES notes(user_id, id) ON DELETE CASCADE
);

CREATE INDEX notes_by_owner ON notes(user_id, deleted_at, updated_at);
CREATE INDEX links_by_target ON note_links(target_id);
CREATE INDEX notes_by_tag ON note_tags(tag_id);

PRAGMA user_version = 1;
COMMIT;
