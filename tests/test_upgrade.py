"""Eski (koordinator/xodim jadvalli) bazani yangi tuzilishga o'tkazish: python tests/test_upgrade.py"""
import asyncio
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

DB = Path(tempfile.mkdtemp()) / "old.db"
os.environ.update(BOT_TOKEN="1:T", WEBAPP_URL="https://example.test", DB_PATH=str(DB))
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, people

old = sqlite3.connect(DB)
old.executescript("""
CREATE TABLE coordinators(id INTEGER PRIMARY KEY, coord_key TEXT, full_name TEXT, direction TEXT, telegram_id INTEGER, is_admin INTEGER, is_busy INTEGER, is_active INTEGER, invite_code TEXT);
CREATE TABLE staff(id INTEGER PRIMARY KEY, full_name TEXT, position TEXT, faculty TEXT, phone TEXT, email TEXT, telegram_id INTEGER, is_active INTEGER, invite_code TEXT);
CREATE TABLE tickets(id INTEGER PRIMARY KEY, student_tg_id INTEGER, staff_id INTEGER, status TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE ticket_messages(id INTEGER PRIMARY KEY, ticket_id INTEGER, sender TEXT, text TEXT, created_at TEXT);
CREATE TABLE applications(id INTEGER PRIMARY KEY, student_tg_id INTEGER, student_name TEXT, phone TEXT, direction TEXT, coord_key TEXT, created_at TEXT);
INSERT INTO coordinators VALUES (1,'timur','Timur','Kibersport',10,1,0,1,'A'),(2,'x','Bloklangan','Sport',NULL,0,0,0,'B');
INSERT INTO staff VALUES (7,'Timur','dean','it','90','t@x.uz',10,1,'C'),(8,'Ustoz','teacher','social','','',20,1,'D');
INSERT INTO tickets VALUES (3,50,8,'open','2026-01-01 00:00:00','2026-01-01 00:00:00');
INSERT INTO ticket_messages VALUES (1,3,'student','Salom','2026-01-01 00:00:00');
INSERT INTO applications VALUES (1,50,'Ali','90','Kibersport','timur','2026-01-01 00:00:00');
""")
old.commit()
old.close()


async def main():
    for _ in range(2):  # ikkinchi ishga tushirish hech narsani o'zgartirmasligi kerak
        await db.init()
        try:
            boss = await people.access(10)
            assert boss.is_full_admin and boss.is_staff and boss.coord_keys == ["timur"], boss
            assert boss.person["phone"] == "90", dict(boss.person)
            assert [c["full_name"] for c in await people.coordinators()] == ["Timur"]
            talk = await db.fetch_one(
                "SELECT c.id, p.full_name, m.text FROM conversations c JOIN people p ON p.id=c.person_id "
                "JOIN conversation_messages m ON m.conversation_id=c.id")
            assert tuple(talk) == (3, "Ustoz", "Salom"), tuple(talk)
            assert (await db.fetch_one("SELECT COUNT(*) FROM people"))[0] == 3
            assert (await db.fetch_one("SELECT coord_key FROM applications"))[0] == "timur"
            assert len(list(DB.parent.glob("*.before-upgrade-*"))) == 1
        finally:
            await db.close()
    print("Upgrade OK")


asyncio.run(main())
