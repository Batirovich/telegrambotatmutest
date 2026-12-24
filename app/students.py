"""Talabalar bazasi va bir martalik ro'yxatdan o'tish.

Kirish Telegram ID orqali avtomatik. Talaba faqat bir marta telefon raqamini (Telegram
tasdiqlagan) va talaba ID sini beradi. Bazadagi ID va telefon mos kelsa, hisob darhol ochiladi,
aks holda so'rov super adminga boradi.
"""
import csv
import io
import re

from . import config, db

COLUMNS = {
    "student_id": {"student_id", "studentid", "id", "talaba_id", "talaba id", "student id"},
    "full_name": {"full_name", "name", "fio", "f.i.o", "ism", "ism familiya", "full name"},
    "faculty": {"faculty", "fakultet"},
    "group_name": {"group", "group_name", "guruh"},
    "phone": {"phone", "telefon", "tel", "telefon raqam"},
}
REASONS = {
    "unknown": "ID bazada yo'q",
    "taken": "Bu ID boshqa akkauntga bog'langan",
    "no_phone": "Bazada telefon ko'rsatilmagan",
    "phone": "Telefon bazadagidan farq qiladi",
    "ok": "Ma'lumotlar mos",
}


class UserError(Exception):
    pass


def clean_id(value) -> str:
    value = re.sub(r"\s", "", str(value or "")).upper()
    return value if re.fullmatch(r"[A-Z0-9][A-Z0-9/_-]{2,29}", value) else ""


def clean_phone(value) -> str:
    """Raqamni 998901234567 ko'rinishiga keltiradi; noto'g'ri bo'lsa bo'sh satr."""
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 9:
        digits = "998" + digits
    return digits if 10 <= len(digits) <= 15 else ""


async def student_by_tg(tg_id):
    return await db.fetch_one("SELECT * FROM students WHERE telegram_id=?", (tg_id,))


async def get_phone(tg_id) -> str:
    row = await db.fetch_one("SELECT phone FROM users WHERE telegram_id=?", (tg_id,))
    return (row and row["phone"]) or ""


async def save_phone(tg_id, phone):
    await db.execute("UPDATE users SET phone=? WHERE telegram_id=?", (clean_phone(phone), tg_id))


async def registration(tg_id):
    return await db.fetch_one("SELECT * FROM registrations WHERE telegram_id=?", (tg_id,))


async def check(student_id, phone) -> str:
    row = await db.fetch_one("SELECT * FROM students WHERE student_id=?", (student_id,))
    if not row:
        return "unknown"
    if row["telegram_id"]:
        return "taken"
    if not row["phone"]:
        return "no_phone"
    return "ok" if row["phone"] == phone else "phone"


async def _link(student_id, tg_id) -> bool:
    """Band bo'lmagan ID ni bog'laydi. Bir vaqtda ikki so'rov kelsa ham faqat bittasi yutadi."""
    changed = await db.execute_count(
        """UPDATE students SET telegram_id=?, registered_at=? WHERE student_id=? AND telegram_id IS NULL
           AND NOT EXISTS (SELECT 1 FROM students WHERE telegram_id=?)""",
        (tg_id, db.now_str(), student_id, tg_id),
    )
    if changed:
        await db.execute("DELETE FROM registrations WHERE telegram_id=?", (tg_id,))
    return bool(changed)


async def register(tg_id, student_id, full_name) -> str:
    """'active' — hisob ochildi, 'pending' — super admin tasdig'i kerak."""
    if await student_by_tg(tg_id):
        return "active"
    old = await registration(tg_id)
    if old and old["status"] == "pending":
        return "pending"
    phone = await get_phone(tg_id)
    if not phone:
        raise UserError("Avval Telegram raqamingizni ulashing.")
    student_id = clean_id(student_id)
    if not student_id:
        raise UserError("Talaba ID noto'g'ri. Talabalik guvohnomangizdagi raqamni kiriting.")
    full_name = " ".join(str(full_name or "").split())
    if not 3 <= len(full_name) <= 100:
        raise UserError("Ism va familiyangizni to'liq yozing.")
    if await check(student_id, phone) == "ok" and await _link(student_id, tg_id):
        return "active"
    await db.execute(
        """INSERT INTO registrations(telegram_id, student_id, full_name, phone, status, created_at)
           VALUES (?,?,?,?,'pending',?)
           ON CONFLICT(telegram_id) DO UPDATE SET student_id=excluded.student_id, full_name=excluded.full_name,
               phone=excluded.phone, status='pending', created_at=excluded.created_at""",
        (tg_id, student_id, full_name, phone, db.now_str()),
    )
    return "pending"


async def pending():
    rows = await db.fetch_all("SELECT * FROM registrations WHERE status='pending' ORDER BY id LIMIT 100")
    result = []
    for r in rows:
        known = await db.fetch_one("SELECT full_name FROM students WHERE student_id=?", (r["student_id"],))
        reason = await check(r["student_id"], r["phone"])
        result.append({
            "id": r["id"], "student_id": r["student_id"], "name": r["full_name"], "phone": "+" + r["phone"],
            "created_at": r["created_at"][:16], "reason": REASONS[reason], "blocked": reason == "taken",
            "known_name": known and known["full_name"],
        })
    return result


async def decide(reg_id, approve):
    r = await db.fetch_one("SELECT * FROM registrations WHERE id=? AND status='pending'", (reg_id,))
    if not r:
        raise UserError("So'rov topilmadi yoki ko'rib chiqilgan.")
    if not approve:
        await db.execute("UPDATE registrations SET status='rejected' WHERE id=?", (reg_id,))
        return r
    if await check(r["student_id"], r["phone"]) == "taken":
        raise UserError("Bu ID boshqa akkauntga bog'langan. Avval talabalar bazasida uni uzing.")
    await db.execute(
        """INSERT INTO students(student_id, full_name, phone, created_at) VALUES (?,?,?,?)
           ON CONFLICT(student_id) DO UPDATE SET phone=excluded.phone""",
        (r["student_id"], r["full_name"], r["phone"], db.now_str()),
    )
    if not await _link(r["student_id"], r["telegram_id"]):
        raise UserError("Bog'lab bo'lmadi: foydalanuvchi allaqachon ro'yxatdan o'tgan.")
    return r


async def upsert_student(data) -> str:
    """Bazaga qo'shadi yoki yangilaydi; Telegram bog'lanishi va bo'sh kelgan maydonlar saqlanadi."""
    student_id = clean_id(data.get("student_id"))
    full_name = " ".join(str(data.get("full_name") or "").split())[:100]
    raw_phone = str(data.get("phone") or "").strip()
    phone = clean_phone(raw_phone)
    # Excel uzun raqamni 9,98E+11 qilib buzishi mumkin: bunday qatorni jim qabul qilib bo'lmaydi
    if not student_id or len(full_name) < 3 or (raw_phone and (not phone or re.search(r"\dE\+", raw_phone, re.I))):
        return "skipped"
    exists = await db.fetch_one("SELECT 1 FROM students WHERE student_id=?", (student_id,))
    await db.execute(
        """INSERT INTO students(student_id, full_name, faculty, group_name, phone, created_at) VALUES (?,?,?,?,?,?)
           ON CONFLICT(student_id) DO UPDATE SET full_name=excluded.full_name,
               faculty=COALESCE(NULLIF(excluded.faculty,''), faculty),
               group_name=COALESCE(NULLIF(excluded.group_name,''), group_name),
               phone=COALESCE(NULLIF(excluded.phone,''), phone)""",
        (student_id, full_name, config.faculty_code(data.get("faculty")) or str(data.get("faculty") or "").strip()[:100],
         str(data.get("group_name") or "").strip()[:50], phone, db.now_str()),
    )
    return "updated" if exists else "added"


def read_csv(content: bytes, columns: dict, required: tuple):
    """(qator raqami, {ustun: qiymat}) larni qaytaradi."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1251", errors="replace")
    if "\0" in text:
        raise UserError("Bu CSV fayl emas. Excelda «CSV UTF-8» formatida saqlang.")
    first = text.split("\n", 1)[0]
    rows = csv.reader(io.StringIO(text), delimiter=max(",;\t", key=first.count))
    header = [c.strip().lower() for c in next(rows, [])]
    index = {}
    for field, names in columns.items():
        for i, title in enumerate(header):
            if title in names:
                index[field] = i
                break
    if not all(name in index for name in required):
        raise UserError("Birinchi qatorda ustun nomlari bo'lishi kerak: " + ", ".join(required))
    return [
        (number, {f: row[i].strip() if i < len(row) else "" for f, i in index.items()})
        for number, row in enumerate(rows, 2)
        if any(c.strip() for c in row)
    ]


async def import_csv(content: bytes) -> dict:
    result = {"added": 0, "updated": 0, "skipped": 0, "bad_rows": []}
    for number, data in read_csv(content, COLUMNS, ("student_id", "full_name")):
        status = await upsert_student(data)
        result[status] += 1
        if status == "skipped" and len(result["bad_rows"]) < 20:
            result["bad_rows"].append(number)
    return result
