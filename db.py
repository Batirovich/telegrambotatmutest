"""SQLite bazasi: jadvallar va so'rov yordamchilari."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import aiosqlite
from dotenv import load_dotenv

load_dotenv()

DB_PATH = os.getenv("DB_PATH", "bot.db")
TZ = ZoneInfo("Asia/Tashkent")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    telegram_id INTEGER PRIMARY KEY,
    full_name   TEXT,
    username    TEXT,
    phone       TEXT,
    role        TEXT NOT NULL DEFAULT 'student',
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS coordinators (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    login         TEXT NOT NULL UNIQUE,
    full_name     TEXT NOT NULL,
    direction     TEXT,
    coord_key     TEXT,
    invite_code   TEXT UNIQUE,
    is_admin      INTEGER NOT NULL DEFAULT 0,
    is_active     INTEGER NOT NULL DEFAULT 1,
    is_busy       INTEGER NOT NULL DEFAULT 0,
    telegram_id   INTEGER UNIQUE,
    last_login    TEXT
);
CREATE TABLE IF NOT EXISTS staff (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    position    TEXT NOT NULL,
    full_name   TEXT NOT NULL,
    login       TEXT UNIQUE,
    invite_code TEXT UNIQUE,
    phone       TEXT,
    email       TEXT,
    faculty     TEXT DEFAULT 'it',
    telegram_id INTEGER UNIQUE,
    is_active   INTEGER NOT NULL DEFAULT 1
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
CREATE TABLE IF NOT EXISTS tickets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_tg_id INTEGER NOT NULL,
    staff_id      INTEGER NOT NULL REFERENCES staff(id),
    status        TEXT NOT NULL DEFAULT 'open',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ticket_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id  INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    sender     TEXT NOT NULL CHECK (sender IN ('student','staff')),
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL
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
CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id   INTEGER NOT NULL,
    action     TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now_str() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


async def _connect():
    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON")
    return conn


async def fetch_one(query, params=()):
    conn = await _connect()
    try:
        async with conn.execute(query, params) as cur:
            return await cur.fetchone()
    finally:
        await conn.close()


async def fetch_all(query, params=()):
    conn = await _connect()
    try:
        async with conn.execute(query, params) as cur:
            return await cur.fetchall()
    finally:
        await conn.close()


async def execute(query, params=()) -> int:
    conn = await _connect()
    try:
        cur = await conn.execute(query, params)
        await conn.commit()
        return cur.lastrowid
    finally:
        await conn.close()


async def execute_count(query, params=()) -> int:
    """O'zgargan qatorlar soni."""
    conn = await _connect()
    try:
        cur = await conn.execute(query, params)
        await conn.commit()
        return cur.rowcount
    finally:
        await conn.close()


async def audit(actor_id, action):
    """Super admin amallari jurnali."""
    await execute("INSERT INTO audit_log(actor_id, action, created_at) VALUES (?,?,?)", (actor_id, action, now_str()))


async def _ensure_column(conn, table: str, column: str, definition: str):
    async with conn.execute(f"PRAGMA table_info({table})") as cur:
        cols = [row["name"] for row in await cur.fetchall()]
    if column not in cols:
        await conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


async def init_db():
    conn = await _connect()
    try:
        await conn.executescript(SCHEMA)
        await _ensure_column(conn, "coordinators", "is_busy", "INTEGER NOT NULL DEFAULT 0")
        await _ensure_column(conn, "coordinators", "invite_code", "TEXT")
        await _ensure_column(conn, "coordinators", "is_active", "INTEGER NOT NULL DEFAULT 1")
        await _ensure_column(conn, "users", "phone", "TEXT")
        await _ensure_column(conn, "applications", "app_code", "TEXT")
        await _ensure_column(conn, "applications", "message_text", "TEXT")
        await _ensure_column(conn, "applications", "file_id", "TEXT")
        await _ensure_column(conn, "applications", "file_type", "TEXT")
        await _ensure_column(conn, "applications", "status", "TEXT NOT NULL DEFAULT 'Kutilmoqda'")
        await _ensure_column(conn, "applications", "reply_text", "TEXT")
        await conn.commit()
    finally:
        await conn.close()
