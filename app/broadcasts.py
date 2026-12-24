"""E'lonlar: kimga yuborish mumkinligi, navbat va yuborish tezligi."""
import asyncio
import logging
from datetime import datetime, timedelta

from aiogram import types
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter

from . import config, db
from .notify import bot

REPEAT = {"once": "bir marta", "daily": "har kuni", "weekly": "har hafta"}
STEP = {"daily": timedelta(days=1), "weekly": timedelta(weeks=1)}
RATE = 25  # Telegram bepul chegarasi soniyasiga ~30 ta xabar
_running = asyncio.Lock()


async def targets(acc) -> dict:
    """Foydalanuvchi e'lon yubora oladigan auditoriyalar: {qiymat: nom}."""
    result = {}
    if acc.is_full_admin:
        result = {"all": "Hamma foydalanuvchilar", "students": "Barcha talabalar", "teachers": "O'qituvchilar",
                  "staff": "Xodimlar", "coordinators": "Koordinatorlar"}
    if acc.is_admin:
        scopes = acc.admin_faculties if acc.admin_faculties is not None else list(config.FACULTIES)
        result.update({f"faculty:{f}": config.FACULTIES[f] for f in scopes})
        groups = await db.fetch_all(
            "SELECT DISTINCT group_name, faculty FROM students WHERE COALESCE(group_name,'')!='' ORDER BY group_name")
        result.update({f"group:{g['group_name']}": f"Guruh {g['group_name']}" for g in groups
                       if acc.is_full_admin or g["faculty"] in scopes})
    for r in acc.roles:
        if r["role"] == "coordinator":
            result[f"dir:{r['coord_key']}"] = f"Ariza yuborganlar: {r['direction']}"
    return result


async def audience(target):
    kind, _, value = target.partition(":")
    linked = "SELECT telegram_id AS id FROM students WHERE telegram_id IS NOT NULL"
    staff = """SELECT DISTINCT p.telegram_id AS id FROM people p JOIN person_roles r ON r.person_id=p.id
               WHERE p.telegram_id IS NOT NULL AND p.is_active=1 AND """
    query, params = {
        "all": ("SELECT telegram_id AS id FROM users", ()),
        "students": (linked, ()),
        "teachers": (staff + "r.role='teacher'", ()),
        "staff": (staff + "r.role IN ('tutor','curator','dean','vice_dean')", ()),
        "coordinators": (staff + "r.role='coordinator'", ()),
        "faculty": (linked + " AND faculty=?", (value,)),
        "group": (linked + " AND group_name=?", (value,)),
        "dir": ("SELECT DISTINCT student_tg_id AS id FROM applications WHERE coord_key=?", (value,)),
    }[kind]
    return [r["id"] for r in await db.fetch_all(query, params)]


async def label(target) -> str:
    kind, _, value = target.partition(":")
    if kind == "faculty":
        return config.FACULTIES.get(value, value)
    if kind == "group":
        return f"Guruh {value}"
    if kind == "dir":
        r = await db.fetch_one("SELECT direction FROM person_roles WHERE coord_key=?", (value,))
        return "Ariza yuborganlar" + (f": {r['direction']}" if r else "")
    return {"all": "Hamma", "students": "Talabalar", "teachers": "O'qituvchilar", "staff": "Xodimlar",
            "coordinators": "Koordinatorlar"}.get(kind, kind)


async def add(uid, d):
    await db.execute(
        """INSERT INTO scheduled_messages(created_by, text, photo_file_id, button_text, button_url, target, send_at, repeat)
           VALUES (?,?,?,?,?,?,?,?)""",
        (uid, d["text"], d["photo"], d["btn_text"], d["btn_url"], d["target"], d["send_at"] or db.now_str(), d["repeat"]))


async def _send_one(uid, m) -> bool:
    markup = None
    if m["button_text"]:
        markup = types.InlineKeyboardMarkup(
            inline_keyboard=[[types.InlineKeyboardButton(text=m["button_text"], url=m["button_url"])]])
    for _ in range(3):
        try:
            if m["photo_file_id"]:
                await bot.send_photo(uid, m["photo_file_id"], caption=m["text"] or None, reply_markup=markup)
            else:
                await bot.send_message(uid, m["text"], reply_markup=markup)
            return True
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramAPIError:
            return False
    return False


async def deliver(m):
    """Xabarlarni parallel, lekin Telegram chegarasidan oshmay yuboradi."""
    slots = asyncio.Semaphore(RATE * 2)
    results = []

    async def one(uid):
        try:
            results.append(await _send_one(uid, m))
        except Exception:
            logging.exception("E'lon yuborishda xatolik")
            results.append(False)
        finally:
            slots.release()

    async with asyncio.TaskGroup() as group:
        for uid in await audience(m["target"]):
            await slots.acquire()
            group.create_task(one(uid))
            await asyncio.sleep(1 / RATE)
    return sum(results), len(results) - sum(results)


async def process_due():
    """Vaqti kelgan e'lonlarni navbat bilan yuboradi."""
    if _running.locked():
        return
    async with _running:
        for m in await db.fetch_all(
            "SELECT * FROM scheduled_messages WHERE status='pending' AND send_at<=? ORDER BY send_at", (db.now_str(),)
        ):
            # Navbat kutayotganda bekor qilingan bo'lishi mumkin
            if not await db.execute_count("UPDATE scheduled_messages SET status='sending' WHERE id=? AND status='pending'",
                                          (m["id"],)):
                continue
            ok, fail = await deliver(m)
            status, send_at = "done", m["send_at"]
            if m["repeat"] in STEP:
                status = "pending"
                at, now = datetime.strptime(send_at, config.FMT), datetime.now(config.TZ).replace(tzinfo=None)
                while at <= now:
                    at += STEP[m["repeat"]]
                send_at = at.strftime(config.FMT)
            await db.execute(
                """UPDATE scheduled_messages SET sent_count=sent_count+?, fail_count=fail_count+?, finished_at=?, send_at=?,
                       status=CASE WHEN status='sending' THEN ? ELSE status END WHERE id=?""",
                (ok, fail, db.now_str(), send_at, status, m["id"]))


async def recover():
    """Yuborish o'rtasida server o'chgan bo'lsa, ikki marta yubormaslik uchun to'xtatilgan deb belgilanadi."""
    await db.execute("UPDATE scheduled_messages SET status='interrupted' WHERE status='sending'")
