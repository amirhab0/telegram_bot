"""
لایه ذخیره‌سازی personnel (همکاران) با SQLite.
تمام تاریخ‌ها сохته شده‌اند به صورت جدایی شده: روز، ماه، سال (شمسی/جلیایی).
"""
import sqlite3
from typing import List, Dict, Optional

DB_PATH = "birthdays.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """ساخت جدول‌ها در صورت عدم وجود."""
    conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS personnel (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                day INTEGER NOT NULL,
                month INTEGER NOT NULL,
                year INTEGER NOT NULL,
                added_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(name, day, month, year)
            )
            """
        )
        conn.commit()
    finally:
        conn.close()

    init_auth()


def add_person(name: str, day: int, month: int, year: int) -> bool:
    """
    افزودن یک نفر. اگر تکراری باشد (نام و تاریخ یکسان)، اضافه نمی‌شود و False برمی‌گرداند.
    """
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO personnel (name, day, month, year) VALUES (?, ?, ?, ?)",
            (name.strip(), day, month, year),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        # تکراری است
        return False
    finally:
        conn.close()


def add_people(people: List[Dict]) -> Dict[str, int]:
    """
    افزودن چند نفر. خروجی: تعداد اضافه‌شده و تکراری‌ها.
    هر آیتم باید کلیدهای name, day, month, year داشته باشد.
    """
    added = 0
    skipped = 0
    for p in people:
        if add_person(p["name"], int(p["day"]), int(p["month"]), int(p["year"])):
            added += 1
        else:
            skipped += 1
    return {"added": added, "skipped": skipped}


def replace_people(people: List[Dict]) -> Dict[str, int]:
    """Replace the full personnel list in one transaction, skipping duplicate rows."""
    conn = get_connection()
    added = 0
    skipped = 0
    try:
        with conn:
            conn.execute("DELETE FROM personnel")
            for person in people:
                try:
                    conn.execute(
                        "INSERT INTO personnel (name, day, month, year) VALUES (?, ?, ?, ?)",
                        (
                            str(person["name"]).strip(),
                            int(person["day"]),
                            int(person["month"]),
                            int(person["year"]),
                        ),
                    )
                    added += 1
                except sqlite3.IntegrityError:
                    skipped += 1
        return {"added": added, "skipped": skipped}
    finally:
        conn.close()


def get_all_people() -> List[Dict]:
    """بازگرداندن لیست تمام افراد ذخیره‌شده."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id, name, day, month, year, added_at FROM personnel ORDER BY month, day, name"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_people_birthday_today(day: int, month: int) -> List[Dict]:
    """برگرداندن افرادی که امروز تولدشان است (بر اساس روز و ماه، سال نادیده گرفته می‌شود)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id, name, day, month, year FROM personnel WHERE day = ? AND month = ? ORDER BY name",
            (day, month),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def delete_person(person_id: int) -> bool:
    """حذف یک نفر بر اساس id. True اگر حذف شد."""
    conn = get_connection()
    try:
        cur = conn.execute("DELETE FROM personnel WHERE id = ?", (person_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def update_person(person_id: int, name: str, day: int, month: int, year: int) -> bool:
    """Update a person's name and birthday. Return False if it duplicates another row."""
    conn = get_connection()
    try:
        cur = conn.execute(
            "UPDATE personnel SET name = ?, day = ?, month = ?, year = ? WHERE id = ?",
            (name.strip(), day, month, year, person_id),
        )
        conn.commit()
        return cur.rowcount > 0
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def count_people() -> int:
    conn = get_connection()
    try:
        row = conn.execute("SELECT COUNT(*) AS c FROM personnel").fetchone()
        return row["c"]
    finally:
        conn.close()


# --------------------------------------------------------------- دسترسی‌ها ---
def init_auth() -> None:
    """ساخت جدول کاربران مجاز در صورت عدم وجود."""
    conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS authorized_users (
                user_id INTEGER PRIMARY KEY,
                added_at TEXT NOT NULL DEFAULT (datetime('now')),
                added_by INTEGER
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def is_authorized(user_id: int, owner_id: Optional[int] = None) -> bool:
    """بررسی دسترسی کاربر (صاحب ربات همیشه دسترسی دارد)."""
    if owner_id is not None and user_id == owner_id:
        return True
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT 1 FROM authorized_users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def add_authorized(user_id: int, added_by: int) -> bool:
    """افزودن یک کاربر مجاز. اگر قبلاً باشد False برمی‌گرداند."""
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO authorized_users (user_id, added_by) VALUES (?, ?)",
            (user_id, added_by),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def remove_authorized(user_id: int) -> bool:
    """حذف یک کاربر مجاز.True اگر حذف شد."""
    conn = get_connection()
    try:
        cur = conn.execute(
            "DELETE FROM authorized_users WHERE user_id = ?", (user_id,)
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def get_authorized() -> List[Dict]:
    """بازگرداندن لیست کاربران مجاز."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT user_id, added_at, added_by FROM authorized_users ORDER BY user_id"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_admin_ids(owner_id: Optional[int] = None) -> List[int]:
    """Return the owner and all authorized user IDs without duplicates."""
    admin_ids = [row["user_id"] for row in get_authorized()]
    if owner_id:
        admin_ids.append(owner_id)
    return list(dict.fromkeys(admin_ids))
