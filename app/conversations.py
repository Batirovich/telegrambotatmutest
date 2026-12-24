"""Talaba va xodim o'rtasidagi suhbatlar."""
from . import db, notify
from .students import UserError

SELECT = """SELECT c.*, p.full_name AS staff_name, p.telegram_id AS staff_tg_id FROM conversations c
            JOIN people p ON p.id=c.person_id"""


async def participant(uid, conversation_id):
    """(suhbat, 'student' | 'staff'); begona odamga ruxsat yo'q."""
    c = await db.fetch_one(f"{SELECT} WHERE c.id=?", (conversation_id,))
    if c and c["student_tg_id"] == uid:
        return c, "student"
    if c and c["staff_tg_id"] == uid:
        return c, "staff"
    raise UserError("Suhbat topilmadi yoki ruxsat yo'q")


async def create(acc, person_id, text) -> int:
    now = db.now_str()
    conversation_id = await db.execute(
        "INSERT INTO conversations(student_tg_id, person_id, created_at, updated_at) VALUES (?,?,?,?)",
        (acc.uid, person_id, now, now))
    await post(acc, conversation_id, text)
    return conversation_id


async def post(acc, conversation_id, text):
    c, side = await participant(acc.uid, conversation_id)
    if c["status"] == "closed":
        raise UserError("Bu suhbat yopilgan")
    now = db.now_str()
    await db.execute("INSERT INTO conversation_messages(conversation_id, sender, text, created_at) VALUES (?,?,?,?)",
                     (c["id"], side, text, now))
    await db.execute("UPDATE conversations SET status=?, updated_at=? WHERE id=?",
                     ("open" if side == "student" else "answered", now, c["id"]))
    tail = "\n\n↩️ Javob berish uchun shu xabarga Reply qiling yoki ilovani oching."
    if side == "student":
        await notify.send(c["staff_tg_id"], f"🎫 #T{c['id']}\n👤 {acc.name}\n\n{text}{tail}",
                          notify.open_app([("✅ Suhbatni yopish", f"cls_{c['id']}")]))
    else:
        await notify.send(c["student_tg_id"], f"📩 #T{c['id']}\n👤 {c['staff_name']}\n\n{text}{tail}")


async def close(uid, conversation_id):
    c, side = await participant(uid, conversation_id)
    if side != "staff":
        raise UserError("Suhbatni faqat xodim yopadi")
    if await db.execute_count("UPDATE conversations SET status='closed', updated_at=? WHERE id=? AND status!='closed'",
                              (db.now_str(), c["id"])):
        await notify.send(c["student_tg_id"], f"✅ #T{c['id']} suhbat yopildi.")


async def listing(where, param):
    rows = await db.fetch_all(
        f"""SELECT c.id, c.status, c.updated_at, p.full_name AS staff_name,
                   COALESCE(s.full_name, u.full_name, 'Talaba') AS student_name, s.group_name,
                   (SELECT text FROM conversation_messages m WHERE m.conversation_id=c.id ORDER BY m.id DESC LIMIT 1) AS last
            FROM conversations c JOIN people p ON p.id=c.person_id
            LEFT JOIN students s ON s.telegram_id=c.student_tg_id LEFT JOIN users u ON u.telegram_id=c.student_tg_id
            WHERE {where} ORDER BY c.status='closed', c.updated_at DESC LIMIT 100""", (param,))
    return [{"id": r["id"], "status": r["status"], "updated_at": r["updated_at"][:16], "staff": r["staff_name"],
             "student": r["student_name"], "group": r["group_name"], "last": (r["last"] or "")[:120]} for r in rows]
