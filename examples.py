"""Небольшой набор заметок для знакомства с интерфейсом. Только по кнопке."""

EXAMPLES = [
    ("Метод второго мозга", "Личное", ["идеи", "знания"],
     """Второй мозг — это личная система хранения знаний. Я собираю в ней мысли, выдержки из книг и решения задач, чтобы возвращаться к ним в работе.

## Мой рабочий процесс
1. Сохранить — Записать мысль сразу, пока помню детали.
2. Разобрать — Добавить теги и выбрать подходящую папку.
3. Связать — Найти, где эта идея пригодится в других заметках."""),
    ("Идеи для LegendBot", "LegendBot", ["идеи"],
     "Еженедельные события на арене и новые награды за серии побед.\n\n## Вопросы\nКак дать новичкам шанс в первом турнире?"),
    ("Основы Flask", "Разработка", ["python"],
     "Маршруты, шаблоны и структура первого приложения на Python.\n\n## Маршрут\nFlask выбирает функцию по адресу запроса. Она получает данные и передаёт их в HTML-шаблон."),
    ("Архитектура MindVault", "Разработка", ["python"],
     "Как связать заметки, папки и теги в одной базе данных.\n\nУ каждой заметки один владелец, а тегов может быть несколько."),
    ("Закон сохранения энергии", "Учёба", ["знания"],
     "Полная энергия замкнутой системы остаётся постоянной.\n\n## Пример\nКогда маятник поднимается, его скорость уменьшается, а потенциальная энергия растёт."),
    ("Заметки на полях", "Книги", ["чтение"],
     "Даниэль Канеман. Думай медленно… решай быстро.\n\nКакие решения я принимаю автоматически?"),
    ("План на декабрь", "Личное", ["идеи"],
     "Закончить прототип, разобрать конспекты по физике и выбрать новую книгу."),
    ("Метод PARA", "Личное", ["знания"],
     "Четыре группы для организации материалов — проекты, сферы ответственности, ресурсы и архив."),
    ("Память", "Учёба", ["чтение"],
     "После чтения закрыть книгу и своими словами записать основные идеи. Через день попробовать повторить."),
]


def create_examples(db, owner):
    # Пользователь мог создать папки и теги ещё до первой заметки.
    roots = db.execute(
        "SELECT id, name FROM folders WHERE user_id = ? AND parent_id IS NULL", (owner,)
    )
    existing = {row["name"].casefold(): row["id"] for row in roots}
    folders = {}
    for name in ["Личное", "Учёба", "Разработка", "LegendBot", "Книги"]:
        if name.casefold() in existing:
            folders[name] = existing[name.casefold()]
            continue
        folders[name] = db.execute(
            "INSERT INTO folders (user_id, name) VALUES (?, ?)", (owner, name)
        ).lastrowid

    rows = db.execute("SELECT id, name_key FROM tags WHERE user_id = ?", (owner,))
    tags = {row["name_key"]: row["id"] for row in rows}
    for name in ["идеи", "python", "чтение", "знания"]:
        if name in tags:
            continue
        tags[name] = db.execute(
            "INSERT INTO tags (user_id, name, name_key) VALUES (?, ?, ?)", (owner, name, name)
        ).lastrowid

    ids = []
    for index in reversed(range(len(EXAMPLES))):
        title, folder, labels, body = EXAMPLES[index]
        # Разные даты показывают группировку по дням.
        age = [0, 0, 0, 1, 1, 3, 5, 6, 8][index]
        result = db.execute(
            """INSERT INTO notes (user_id, folder_id, title, body, search_text, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, datetime('now', ?), datetime('now', ?))""",
            (owner, folders[folder], title, body, (title + "\n" + body).casefold(),
             f"-{age} days", f"-{age} days"),
        )
        ids.insert(0, result.lastrowid)
        for label in labels:
            db.execute("INSERT INTO note_tags VALUES (?, ?, ?)", (owner, result.lastrowid, tags[label]))

    for source, target in [(0, 3), (0, 5), (0, 6), (0, 7), (0, 8), (2, 3), (1, 2)]:
        db.execute("INSERT INTO note_links VALUES (?, ?, ?)", (owner, ids[source], ids[target]))
