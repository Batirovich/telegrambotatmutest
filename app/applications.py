"""Arizalar: yaratish, ko'rish huquqi, javob berish, hisobot."""
import csv
import html
import io
from datetime import datetime, timedelta

from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile

from . import config, db, notify, people, students
from .students import UserError

WAIT, WORK, DONE = "Kutilmoqda", "Ko‘rib chiqilmoqda", "Hal qilindi"
STATUSES = {"wait": WAIT, "work": WORK, "done": DONE}
QUICK = {
    "accepted": "Qabul qilindi",
    "info": "Qo‘shimcha ma’lumot kerak",
    "deanery": "Dekanatga yo‘naltirildi",
    "solved": "Hal qilindi",
}
JOINED = "applications a LEFT JOIN students s ON s.telegram_id=a.student_tg_id"


def scope(acc):
    """Foydalanuvchi ko'ra oladigan arizalar uchun SQL sharti."""
    if acc.is_full_admin:
        return "1=1", []
    parts, params = [], []
    for column, values in (("a.coord_key", acc.coord_keys), ("s.faculty", acc.admin_faculties or [])):
        if values:
            parts.append(f"{column} IN ({','.join('?' * len(values))})")
            params += values
    return ("(" + " OR ".join(parts) + ")") if parts else "1=0", params


async def visible(acc, app_id):
    where, params = scope(acc)
    row = await db.fetch_one(
        f"SELECT a.*, s.student_id, s.group_name FROM {JOINED} WHERE a.id=? AND {where}", (app_id, *params))
    if not row:
        raise UserError("Ariza topilmadi yoki ruxsat yo'q")
    return row


def code(row):
    return row["app_code"] or f"#AR-{100 + row['id']}"


async def create(acc, coord_key, note, file_id=None, file_type=None):
    c = await people.coordinator(coord_key)
    if not c:
        raise UserError("Koordinatorni tanlang")
    phone = (acc.student and acc.student["phone"]) or await students.get_phone(acc.uid)
    app_id = await db.execute(
        """INSERT INTO applications(student_tg_id, student_name, phone, direction, coord_key, message_text,
               file_id, file_type, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (acc.uid, acc.name, "+" + phone if phone else "", c["direction"], coord_key, note, file_id, file_type, WAIT,
         db.now_str()),
    )
    app_code = f"#AR-{100 + app_id}"
    await db.execute("UPDATE applications SET app_code=? WHERE id=?", (app_code, app_id))
    if c["telegram_id"]:
        if file_id:
            try:
                await notify.send_file(c["telegram_id"], file_id, file_type)
            except TelegramAPIError:
                pass
        e = html.escape
        await notify.send(
            c["telegram_id"],
            f"🆕 <b>Yangi ariza ({app_code})</b>\n👤 {e(acc.name)}\n🎯 {e(c['direction'])}\n\n{e(note)}",
            notify.open_app(*[[(QUICK[k], f"qrep:{app_id}:{k}") for k in pair]
                              for pair in (("accepted", "info"), ("deanery", "solved"))]),
            parse_mode="HTML",
        )
    return app_code, bool(c["is_busy"])


async def reply(acc, app_id, text, status):
    if status not in (WORK, DONE):
        raise UserError("Holatni tanlang")
    row = await visible(acc, app_id)
    now = db.now_str()
    await db.execute(
        "INSERT INTO application_replies(application_id, author, text, status, created_at) VALUES (?,?,?,?,?)",
        (row["id"], acc.name, text, status, now))
    await db.execute(
        "UPDATE applications SET status=?, reply_text=?, replied_at=COALESCE(replied_at, ?) WHERE id=?",
        (status, text, now, row["id"]))
    await notify.send(
        row["student_tg_id"],
        f"🔔 <b>{code(row)}</b> arizangizga javob\n📌 Holat: <b>{status}</b>\n\n{html.escape(text)}",
        parse_mode="HTML")


async def quick_reply(acc, app_id, key):
    if key not in QUICK:
        raise UserError("Noma'lum javob")
    await reply(acc, app_id, QUICK[key], DONE if key == "solved" else WORK)


async def replies(app_id):
    rows = await db.fetch_all("SELECT * FROM application_replies WHERE application_id=? ORDER BY id", (app_id,))
    return [{"author": r["author"], "text": r["text"], "status": r["status"], "at": r["created_at"][:16]} for r in rows]


def like(text):
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def search(acc, status, text, page, size=50):
    where, params = scope(acc)
    if text:
        where += """ AND (a.student_name LIKE ? ESCAPE '\\' OR a.app_code LIKE ? ESCAPE '\\' OR s.student_id LIKE ? ESCAPE '\\'
                     OR a.direction LIKE ? ESCAPE '\\' OR a.message_text LIKE ? ESCAPE '\\')"""
        params += [like(text)] * 5
    counts = {r["status"]: r["n"] for r in await db.fetch_all(
        f"SELECT a.status, COUNT(*) AS n FROM {JOINED} WHERE {where} GROUP BY a.status", params)}
    rows = await db.fetch_all(
        f"""SELECT a.*, s.student_id, s.group_name FROM {JOINED} WHERE {where} AND a.status=?
            ORDER BY a.id {'ASC' if status == 'wait' else 'DESC'} LIMIT ? OFFSET ?""",
        (*params, STATUSES[status], size, page * size))
    return {k: counts.get(v, 0) for k, v in STATUSES.items()}, rows


async def stats(acc):
    where, params = scope(acc)
    now = datetime.now(config.TZ)
    late = (now - timedelta(hours=config.REMIND_HOURS)).strftime(config.FMT)
    month = (now - timedelta(days=30)).strftime(config.FMT)
    base = f"FROM {JOINED} WHERE {where}"
    total = await db.fetch_one(
        f"""SELECT COUNT(*) AS total, COALESCE(SUM(a.created_at >= ?),0) AS today,
                   COALESCE(SUM(a.status=?),0) AS waiting,
                   COALESCE(SUM(a.status=? AND a.created_at < ?),0) AS late,
                   AVG(CASE WHEN a.created_at >= ? THEN (julianday(a.replied_at)-julianday(a.created_at))*24 END) AS hours
            {base}""",
        (now.strftime("%Y-%m-%d"), WAIT, WAIT, late, month, *params))
    top = await db.fetch_all(
        f"SELECT a.direction AS name, COUNT(*) AS cnt {base} GROUP BY a.direction ORDER BY cnt DESC LIMIT 5", params)
    faculties = await db.fetch_all(
        f"SELECT COALESCE(NULLIF(s.faculty,''),'-') AS name, COUNT(*) AS cnt {base} GROUP BY 1 ORDER BY cnt DESC LIMIT 6", params)
    return {
        **{k: total[k] for k in ("total", "today", "waiting", "late")},
        "hours": total["hours"] and round(total["hours"], 1),
        "late_after": config.REMIND_HOURS,
        "top": [dict(r) for r in top],
        "faculties": [
            {"name": config.FACULTIES.get(r["name"], "Ko'rsatilmagan" if r["name"] == "-" else r["name"]), "cnt": r["cnt"]}
            for r in faculties],
    }


def _cell(value):
    # Formulaga o'xshash matn Excelda bajarilib ketmasligi uchun
    value = str(value or "")
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


async def export(acc) -> BufferedInputFile:
    where, params = scope(acc)
    rows = await db.fetch_all(
        f"SELECT a.*, s.student_id, s.group_name FROM {JOINED} WHERE {where} ORDER BY a.id DESC", params)
    if not rows:
        raise UserError("Eksport qilish uchun arizalar yo'q")
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["Kod", "Talaba", "Talaba ID", "Guruh", "Telefon", "Yo'nalish", "Matn", "Holat", "Javob", "Sana"])
    for a in rows:
        out.writerow([_cell(x) for x in (
            code(a), a["student_name"], a["student_id"], a["group_name"], (a["phone"] or "").lstrip("+"), a["direction"],
            a["message_text"], a["status"], a["reply_text"], a["created_at"])])
    return BufferedInputFile(buf.getvalue().encode("utf-8-sig"),
                             filename=f"arizalar_{datetime.now(config.TZ):%Y%m%d_%H%M}.csv")


async def remind():
    """Uzoq javobsiz qolgan arizalar haqida koordinator va super adminga bir marta eslatadi."""
    late = (datetime.now(config.TZ) - timedelta(hours=config.REMIND_HOURS)).strftime(config.FMT)
    rows = await db.fetch_all(
        "SELECT * FROM applications WHERE status=? AND created_at<? AND reminded_at IS NULL ORDER BY id LIMIT 500",
        (WAIT, late))
    groups = {}
    for a in rows:
        groups.setdefault(a["coord_key"], []).append(a)
        await db.execute("UPDATE applications SET reminded_at=? WHERE id=?", (db.now_str(), a["id"]))
    summary = []
    for key, items in groups.items():
        c = await people.coordinator(key)
        await notify.send(c and c["telegram_id"],
                          f"⏰ {len(items)} ta ariza {config.REMIND_HOURS} soatdan beri javob kutmoqda: "
                          + ", ".join(code(a) for a in items[:10]))
        summary.append(f"{items[0]['direction']}: {len(items)}")
    if summary:
        await notify.supers(f"⏰ {config.REMIND_HOURS} soatdan beri javobsiz arizalar\n" + "\n".join(summary[:30]))
