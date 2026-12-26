"""Обзор строится только по записям вне корзины."""
from calendar import Calendar
from collections import Counter
from datetime import date, timedelta

MONTHS = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split()


def overview(db, user_id, offset):
    today = date.today()
    month = today.replace(day=1)
    for _ in range(offset):
        month = (month - timedelta(days=1)).replace(day=1)

    days = Counter()
    months = Counter()
    words = 0
    rows = db.execute(
        """SELECT date(created_at, 'localtime') AS day, body
           FROM notes WHERE user_id = ? AND deleted_at IS NULL""", (user_id,)
    )
    for row in rows:
        day = date.fromisoformat(row["day"])
        days[day] += 1
        months[day.replace(day=1)] += 1
        words += len(row["body"].split())

    links = db.execute(
        """SELECT count(*) FROM note_links AS link
           JOIN notes AS source ON source.id = link.source_id
           JOIN notes AS target ON target.id = link.target_id
           WHERE link.user_id = ? AND source.deleted_at IS NULL AND target.deleted_at IS NULL""",
        (user_id,),
    ).fetchone()[0]

    # Справа на графике всегда выбранный месяц.
    bars = []
    cursor = month
    for _ in range(6):
        bars.append((MONTHS[cursor.month - 1][:3], months[cursor]))
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    bars.reverse()
    weeks = Calendar().monthdatescalendar(month.year, month.month)
    return dict(words=words, links=links, days=days, weeks=weeks, today=today,
                month=month, title=f"{MONTHS[month.month - 1]} {month.year}",
                count=months[month], offset=offset, bars=bars,
                peak=max(1, max(value for label, value in bars)),
                older=bool(days and min(days) < month))
