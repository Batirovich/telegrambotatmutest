"""SQLite bazasi: jadvallar, eski bazani yangilash va so'rov yordamchilari."""
import os
import sqlite3
from datetime import datetime

import aiosqlite

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    telegram_id INTEGER PRIMARY KEY,
    full_name   TEXT,
    username    TEXT,
    phone       TEXT,
    role        TEXT NOT NULL DEFAULT 'student',
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS students (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id    TEXT NOT NULL UNIQUE,
    full_name     TEXT NOT NULL,
    faculty       TEXT,
    group_name    TEXT,
    phone         TEXT,
    telegram_id   INTEGER UNIQUE,
    created_at    TEXT NOT NULL,
    registered_at TEXT
);
CREATE TABLE IF NOT EXISTS registrations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER NOT NULL UNIQUE,
    student_id  TEXT NOT NULL,
    full_name   TEXT NOT NULL,
    phone       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS people (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name    TEXT NOT NULL,
    phone        TEXT,
    email        TEXT,
    faculty      TEXT,
    telegram_id  INTEGER UNIQUE,
    code_hash    TEXT UNIQUE,
    code_expires TEXT,
    is_active    INTEGER NOT NULL DEFAULT 1,
    is_busy      INTEGER NOT NULL DEFAULT 0,
    last_login   TEXT,
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS person_roles (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    role      TEXT NOT NULL,
    direction TEXT,
    coord_key TEXT UNIQUE,
    faculty   TEXT
);
CREATE TABLE IF NOT EXISTS applications (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    app_code      TEXT,
    student_tg_id INTEGER NOT NULL,
    student_name  TEXT NOT NULL,
    phone         TEXT NOT NULL,
    direction     TEXT NOT NULL,
    coord_key     TEXT,
    message_text  TEXT,
    file_id       TEXT,
    file_type     TEXT,
    status        TEXT NOT NULL DEFAULT 'Kutilmoqda',
    reply_text    TEXT,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS application_replies (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    author         TEXT NOT NULL,
    text           TEXT NOT NULL,
    status         TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_tg_id INTEGER NOT NULL,
    person_id     INTEGER NOT NULL REFERENCES people(id),
    status        TEXT NOT NULL DEFAULT 'open',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    sender          TEXT NOT NULL CHECK (sender IN ('student','staff')),
    text            TEXT NOT NULL,
    created_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scheduled_messages (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_by    INTEGER NOT NULL,
    text          TEXT,
    photo_file_id TEXT,
    button_text   TEXT,
    button_url    TEXT,
    target        TEXT NOT NULL DEFAULT 'all',
    send_at       TEXT NOT NULL,
    repeat        TEXT NOT NULL DEFAULT 'once',
    status        TEXT NOT NULL DEFAULT 'pending',
    sent_count    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS faq (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    question   TEXT NOT NULL,
    answer     TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id   INTEGER NOT NULL,
    action     TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""
# Eski bazalarda bo'lmasligi mumkin bo'lgan ustunlar
COLUMNS = {
    "users": {"phone": "TEXT"},
    "applications": {
        "app_code": "TEXT", "message_text": "TEXT", "file_id": "TEXT", "file_type": "TEXT",
        "status": "TEXT NOT NULL DEFAULT 'Kutilmoqda'", "reply_text": "TEXT",
        "replied_at": "TEXT", "reminded_at": "TEXT",
    },
    "scheduled_messages": {"fail_count": "INTEGER NOT NULL DEFAULT 0", "finished_at": "TEXT"},
}
INDEXES = """
CREATE INDEX IF NOT EXISTS ix_app_student ON applications(student_tg_id);
CREATE INDEX IF NOT EXISTS ix_app_coord ON applications(coord_key, status);
CREATE INDEX IF NOT EXISTS ix_app_created ON applications(created_at);
CREATE INDEX IF NOT EXISTS ix_reply_app ON application_replies(application_id);
CREATE INDEX IF NOT EXISTS ix_conv_student ON conversations(student_tg_id);
CREATE INDEX IF NOT EXISTS ix_conv_person ON conversations(person_id);
CREATE INDEX IF NOT EXISTS ix_msg_conv ON conversation_messages(conversation_id);
CREATE INDEX IF NOT EXISTS ix_roles_person ON person_roles(person_id);
CREATE INDEX IF NOT EXISTS ix_sched ON scheduled_messages(status, send_at);
"""

_conn = None


def now_str() -> str:
    return datetime.now(config.TZ).strftime(config.FMT)


async def fetch_one(query, params=()):
    async with _conn.execute(query, params) as cur:
        return await cur.fetchone()


async def fetch_all(query, params=()):
    async with _conn.execute(query, params) as cur:
        return await cur.fetchall()


async def execute(query, params=()) -> int:
    async with _conn.execute(query, params) as cur:
        return cur.lastrowid


async def execute_count(query, params=()) -> int:
    """O'zgargan qatorlar soni."""
    async with _conn.execute(query, params) as cur:
        return cur.rowcount


async def audit(actor_id, action):
    await execute("INSERT INTO audit_log(actor_id, action, created_at) VALUES (?,?,?)", (actor_id, action, now_str()))


def _upgrade(path):
    """Jadvallarni yaratadi va eski (koordinator/xodim jadvalli) bazani bitta odamlar ro'yxatiga o'tkazadi."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        old = {"coordinators", "staff"} <= tables
        if old:
            copy = f"{path}.before-upgrade-{datetime.now(config.TZ):%Y%m%d-%H%M%S}.db"
            conn.execute("VACUUM INTO ?", (copy,))
            os.chmod(copy, 0o600)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        for table, columns in COLUMNS.items():
            have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for name, definition in columns.items():
                if name not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        conn.executescript(INDEXES)
        if old:
            conn.execute("BEGIN IMMEDIATE")
            try:
                _move_people(conn, tables)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
    finally:
        conn.close()


def _move_people(conn, tables):
    def add(row, **extra):
        # Bitta Telegram akkaunt ikki jadvalda bo'lsa, bu bitta odam
        if row["telegram_id"]:
            same = conn.execute("SELECT id FROM people WHERE telegram_id=?", (row["telegram_id"],)).fetchone()
            if same:
                conn.execute(
                    "UPDATE people SET phone=COALESCE(phone,?), email=COALESCE(email,?), faculty=COALESCE(faculty,?) WHERE id=?",
                    (extra.get("phone"), extra.get("email"), extra.get("faculty"), same["id"]))
                return same["id"]
        keys = row.keys()
        return conn.execute(
            """INSERT INTO people(full_name, phone, email, faculty, telegram_id, is_active, is_busy, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (row["full_name"], extra.get("phone"), extra.get("email"), extra.get("faculty"), row["telegram_id"],
             row["is_active"] if "is_active" in keys else 1, row["is_busy"] if "is_busy" in keys else 0, now_str()),
        ).lastrowid

    for c in conn.execute("SELECT * FROM coordinators ORDER BY id").fetchall():
        pid = add(c)
        conn.execute("INSERT INTO person_roles(person_id, role, direction, coord_key) VALUES (?,'coordinator',?,?)",
                     (pid, c["direction"], c["coord_key"]))
        if c["is_admin"]:
            conn.execute("INSERT INTO person_roles(person_id, role) VALUES (?,'admin')", (pid,))
    ids = {}
    for s in conn.execute("SELECT * FROM staff ORDER BY id").fetchall():
        ids[s["id"]] = pid = add(s, phone=s["phone"], email=s["email"], faculty=s["faculty"])
        conn.execute("INSERT INTO person_roles(person_id, role) VALUES (?,?)", (pid, s["position"]))
    if "tickets" in tables:
        for t in conn.execute("SELECT * FROM tickets").fetchall():
            conn.execute(
                "INSERT INTO conversations(id, student_tg_id, person_id, status, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                (t["id"], t["student_tg_id"], ids[t["staff_id"]], t["status"], t["created_at"], t["updated_at"]))
        conn.execute("""INSERT INTO conversation_messages(id, conversation_id, sender, text, created_at)
                        SELECT id, ticket_id, sender, text, created_at FROM ticket_messages""")
        conn.execute("DROP TABLE ticket_messages")
        conn.execute("DROP TABLE tickets")
    conn.execute("DROP TABLE staff")
    conn.execute("DROP TABLE coordinators")


async def init():
    global _conn
    _upgrade(config.DB_PATH)
    os.chmod(config.DB_PATH, 0o600)
    _conn = await aiosqlite.connect(config.DB_PATH, isolation_level=None)
    _conn.row_factory = aiosqlite.Row
    for pragma in ("foreign_keys = ON", "busy_timeout = 5000", "synchronous = NORMAL"):
        await _conn.execute(f"PRAGMA {pragma}")


async def close():
    if _conn:
        await _conn.close()
