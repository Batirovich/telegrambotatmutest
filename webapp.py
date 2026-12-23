"""Mini App uchun web-server: statik sahifa va JSON API.

Bot mantiqi va bazasi bot.py da; `core` — shu modulning o'zi.
Har bir so'rov Telegram imzolagan initData bilan tekshiriladi.
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aiogram import types
from aiogram.exceptions import TelegramAPIError
from aiogram.utils.web_app import safe_parse_webapp_init_data
from aiohttp import web

import accounts
import db

STATIC = Path(__file__).parent / "static"
MAX_FILE = 10 * 1024 * 1024
MAX_AGE = timedelta(hours=24)
# Ro'yxatdan o'tmaganlar uchun ochiq yo'llar
PUBLIC = {"/api/me", "/api/register", "/api/login"}
FACULTIES = {"it": "Raqamli texnologiyalar fakulteti", "social": "Ijtimoiy fanlar fakulteti"}
CSP = (
    "default-src 'self'; script-src 'self' https://telegram.org; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'"
)

CORE = web.AppKey("core", object)
routes = web.RouteTableDef()


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def forbidden():
    return ApiError("Ruxsat yo'q", 403)


@web.middleware
async def api_middleware(request, handler):
    if not request.path.startswith("/api/"):
        response = await handler(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["Cache-Control"] = "no-cache"
        return response
    core = request.app[CORE]
    try:
        scheme, _, init_data = request.headers.get("Authorization", "").partition(" ")
        try:
            data = safe_parse_webapp_init_data(core.TOKEN, init_data)
        except ValueError:
            data = None
        if scheme != "tma" or not data or not data.user:
            raise ApiError("Ilovani Telegram ichidan oching.", 401)
        if datetime.now(timezone.utc) - data.auth_date > MAX_AGE:
            raise ApiError("Sessiya eskirgan. Ilovani yopib, qaytadan oching.", 401)
        u = data.user
        request["user"] = types.User(
            id=u.id, is_bot=False, first_name=u.first_name, last_name=u.last_name, username=u.username
        )
        if request.path.startswith("/api/admin/") and not core.is_super(u.id):
            raise forbidden()
        if request.path not in PUBLIC and not await core.identity(u.id):
            raise ApiError("Avval ro'yxatdan o'ting", 403)
        result = await handler(request)
        return web.json_response(result if result is not None else {"ok": True})
    except accounts.AccountError as e:
        return web.json_response({"error": str(e)}, status=400)
    except ApiError as e:
        return web.json_response({"error": e.message}, status=e.status)
    except web.HTTPRequestEntityTooLarge:
        return web.json_response({"error": "Fayl 10 MB dan oshmasligi kerak."}, status=413)
    except web.HTTPException:
        raise
    except Exception:
        logging.exception("API xatosi: %s %s", request.method, request.path)
        return web.json_response({"error": "Serverda xatolik. Keyinroq urinib ko'ring."}, status=500)


# --- yordamchilar -------------------------------------------------

def ctx(request):
    return request.app[CORE], request["user"]


async def body(request) -> dict:
    try:
        data = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = None
    if not isinstance(data, dict):
        raise ApiError("So'rov noto'g'ri")
    return data


def text_field(data, key, lo, hi, message):
    value = data.get(key)
    value = value.strip() if isinstance(value, str) else ""
    if not lo <= len(value) <= hi:
        raise ApiError(message)
    return value


async def coordinator(request):
    core, user = ctx(request)
    coord = await core.get_coordinator_by_tg(user.id)
    if not coord:
        raise forbidden()
    return coord


async def upload(core, user, data, caption):
    """Faylni foydalanuvchining o'z chatiga yuborib, Telegram file_id sini oladi."""
    field = data.get("file")
    if not isinstance(field, web.FileField):
        return None, None
    content = field.file.read()
    if not content:
        return None, None
    if len(content) > MAX_FILE:
        raise ApiError("Fayl 10 MB dan oshmasligi kerak.")
    file = types.BufferedInputFile(content, filename=field.filename or "fayl")
    try:
        if field.content_type in ("image/jpeg", "image/png"):
            sent = await core.bot.send_photo(user.id, file, caption=caption)
            return sent.photo[-1].file_id, "photo"
        sent = await core.bot.send_document(user.id, file, caption=caption)
        return sent.document.file_id, "document"
    except TelegramAPIError:
        raise ApiError("Fayl yuborilmadi. Avval botga /start yuboring yoki boshqa fayl tanlang.")


def application_json(a):
    return {
        "id": a["id"],
        "code": a["app_code"] or f"#AR-{100 + a['id']}",
        "direction": a["direction"],
        "status": a["status"] or "Kutilmoqda",
        "reply": a["reply_text"],
        "created_at": a["created_at"][:16],
    }


# --- sahifa -------------------------------------------------------

@routes.get("/")
async def index(request):
    return web.FileResponse(STATIC / "index.html")


@routes.get("/{name:app\\.js|style\\.css}")
async def asset(request):
    return web.FileResponse(STATIC / request.match_info["name"])


# --- profil -------------------------------------------------------

@routes.get("/api/me")
async def me(request):
    core, user = ctx(request)
    await core.upsert_user(user)
    coord = await core.get_coordinator_by_tg(user.id)
    staff = await core.get_staff_by_tg(user.id)
    student = await accounts.student_by_tg(user.id)
    phone = await accounts.get_phone(user.id)
    request_row = await accounts.registration(user.id)
    return {
        "name": user.full_name,
        "phone": phone and "+" + phone,
        "is_super": core.is_super(user.id),
        "registration": request_row and request_row["status"],
        "student": student and {
            "name": student["full_name"], "student_id": student["student_id"],
            "faculty": student["faculty"], "group": student["group_name"],
        },
        "coordinator": coord and {
            "name": coord["full_name"],
            "direction": coord["direction"],
            "is_admin": bool(coord["is_admin"]),
            "is_busy": bool(coord["is_busy"]),
            "linked": bool(coord["id"]),
        },
        "staff": staff and {"name": staff["full_name"], "position": core.POSITIONS.get(staff["position"])},
    }


@routes.post("/api/login")
async def login(request):
    core, user = ctx(request)
    data = await body(request)
    code = text_field(data, "code", 1, 64, "Kodni kiriting")
    if await core.link_account("coordinators", code, user) or await core.link_account("staff", code, user):
        return
    raise ApiError("Kod noto'g'ri yoki boshqa akkauntga bog'langan.")


@routes.post("/api/register")
async def register(request):
    core, user = ctx(request)
    data = await body(request)
    await core.upsert_user(user)
    return {"status": await core.register_student(user, data.get("student_id"), data.get("full_name"))}


@routes.post("/api/logout")
async def logout(request):
    core, user = ctx(request)
    await core.unlink_account(user.id)


@routes.get("/api/directory")
async def directory(request):
    core, _ = ctx(request)
    staff = await core.fetch_all("SELECT * FROM staff WHERE is_active=1")
    return {
        "coordinators": [
            {"key": c["coord_key"], "name": c["full_name"], "role": c["direction"]}
            for c in await core.active_coordinators()
        ],
        "faculties": FACULTIES,
        "staff": [
            {
                "id": s["id"],
                "name": s["full_name"],
                "position": core.POSITIONS.get(s["position"], s["position"]),
                "faculty": s["faculty"],
                "phone": s["phone"],
                "email": s["email"],
            }
            for s in staff
        ],
    }


# --- arizalar -----------------------------------------------------

@routes.get("/api/applications/mine")
async def my_applications(request):
    core, user = ctx(request)
    rows = await core.fetch_all(
        "SELECT * FROM applications WHERE student_tg_id=? ORDER BY id DESC LIMIT 50", (user.id,)
    )
    return [application_json(a) for a in rows]


@routes.post("/api/applications")
async def apply(request):
    core, user = ctx(request)
    data = await request.post()
    coord_key = data.get("coord_key")
    if not isinstance(coord_key, str) or not await core.coordinator_by_key(coord_key):
        raise ApiError("Koordinatorni tanlang")
    name, phone = await core.identity(user.id)
    note = text_field(data, "note", 0, 3000, "Izoh 3000 belgidan oshmasligi kerak") or None
    file_id, file_type = await upload(core, user, data, "📎 Arizangizga biriktirilgan fayl")
    code, busy = await core.create_application(user.id, name, phone, coord_key, note, file_id, file_type)
    return {"code": code, "busy": busy}


@routes.get("/api/applications")
async def applications(request):
    core, _ = ctx(request)
    rows = await core.applications_for(await coordinator(request))
    return {
        "total": len(rows),
        "items": [
            {
                **application_json(a),
                "name": a["student_name"],
                "phone": a["phone"],
                "student_id": a["student_id"],
                "group": a["group_name"],
                "note": a["message_text"],
                "has_file": bool(a["file_id"]),
            }
            for a in rows[:200]
        ],
        "replies": core.QUICK_REPLIES,
    }


@routes.post("/api/applications/{id:\\d+}/reply")
async def application_reply(request):
    core, user = ctx(request)
    key = (await body(request)).get("key")
    if not isinstance(key, str) or not await core.reply_application(user.id, int(request.match_info["id"]), key):
        raise forbidden()


@routes.post("/api/applications/{id:\\d+}/file")
async def application_file(request):
    core, user = ctx(request)
    row = await core.own_application(user.id, int(request.match_info["id"]))
    if not row or not row["file_id"]:
        raise forbidden()
    try:
        await core.send_file(user.id, row["file_id"], row["file_type"], caption=row["app_code"])
    except TelegramAPIError:
        raise ApiError("Faylni yuborib bo'lmadi. Avval botga /start yuboring.")


@routes.post("/api/export")
async def export(request):
    core, user = ctx(request)
    rows = await core.applications_for(await coordinator(request))
    if not rows:
        raise ApiError("Eksport qilish uchun arizalar yo'q")
    try:
        await core.bot.send_document(user.id, core.applications_csv(rows), caption="📥 Arizalar ro‘yxati (CSV)")
    except TelegramAPIError:
        raise ApiError("Faylni yuborib bo'lmadi. Avval botga /start yuboring.")


@routes.get("/api/stats")
async def stats(request):
    core, _ = ctx(request)
    await coordinator(request)
    today = datetime.now(core.TZ).strftime("%Y-%m-%d")
    count = lambda row: row["cnt"]  # noqa: E731
    return {
        "today": count(await core.fetch_one(
            "SELECT COUNT(*) AS cnt FROM applications WHERE created_at LIKE ?", (f"{today}%",))),
        "total": count(await core.fetch_one("SELECT COUNT(*) AS cnt FROM applications")),
        "waiting": count(await core.fetch_one(
            "SELECT COUNT(*) AS cnt FROM applications WHERE status='Kutilmoqda'")),
        "students": count(await core.fetch_one("SELECT COUNT(*) AS cnt FROM students WHERE telegram_id IS NOT NULL")),
        "top": [dict(r) for r in await core.fetch_all(
            "SELECT direction, COUNT(*) AS cnt FROM applications GROUP BY direction ORDER BY cnt DESC LIMIT 5")],
    }


@routes.post("/api/busy")
async def busy(request):
    core, user = ctx(request)
    coord = await coordinator(request)
    if not coord["id"]:
        raise forbidden()
    value = int(bool((await body(request)).get("busy")))
    await core.execute("UPDATE coordinators SET is_busy=? WHERE telegram_id=?", (value, user.id))


# --- e'lonlar -----------------------------------------------------

@routes.get("/api/broadcasts")
async def broadcasts(request):
    core, _ = ctx(request)
    await coordinator(request)
    rows = await core.fetch_all("SELECT * FROM scheduled_messages WHERE status='pending' ORDER BY send_at LIMIT 50")
    return [
        {
            "id": r["id"],
            "text": r["text"] or "[rasm]",
            "send_at": r["send_at"][:16],
            "repeat": core.REPEAT_NAMES[r["repeat"]],
            "target": core.TARGET_NAMES[r["target"]],
        }
        for r in rows
    ]


@routes.post("/api/broadcasts")
async def broadcast(request):
    core, user = ctx(request)
    await coordinator(request)
    data = await request.post()
    has_file = isinstance(data.get("file"), web.FileField) and bool(data["file"].filename)
    limit = 1024 if has_file else 4096
    text = text_field(data, "text", 0 if has_file else 1, limit, f"E'lon matnini yozing ({limit} belgigacha)")
    btn_text = text_field(data, "btn_text", 0, 64, "Tugma matni 64 belgidan oshmasligi kerak") or None
    btn_url = text_field(data, "btn_url", 0, 2000, "Havola juda uzun") or None
    if bool(btn_text) != bool(btn_url):
        raise ApiError("Tugma uchun matn va havolani birga kiriting")
    if btn_url and not btn_url.startswith(("http://", "https://", "tg://")):
        raise ApiError("Havola http:// yoki https:// bilan boshlanishi kerak")
    target, repeat = data.get("target"), data.get("repeat") or "once"
    if target not in core.TARGET_NAMES or repeat not in core.REPEAT_NAMES:
        raise ApiError("So'rov noto'g'ri")
    send_at = None
    if data.get("send_at"):
        try:
            when = datetime.strptime(data["send_at"], "%Y-%m-%dT%H:%M").replace(tzinfo=core.TZ)
        except (ValueError, TypeError):
            raise ApiError("Sana va vaqt noto'g'ri")
        if when <= datetime.now(core.TZ):
            raise ApiError("Vaqt kelajakda bo'lishi kerak")
        send_at = when.strftime(core.FMT)

    photo, kind = await upload(core, user, data, "🖼 E'lon rasmi")
    if photo and kind != "photo":
        raise ApiError("E'longa faqat JPG yoki PNG rasm qo'shish mumkin")
    d = {
        "text": text, "photo": photo, "btn_text": btn_text, "btn_url": btn_url,
        "target": target, "send_at": send_at, "repeat": repeat,
    }
    if send_at:
        await core.schedule_broadcast(user.id, d)
    else:
        core.start_broadcast_task(user.id, d)


@routes.post("/api/broadcasts/{id:\\d+}/cancel")
async def broadcast_cancel(request):
    core, _ = ctx(request)
    await coordinator(request)
    await core.execute(
        "UPDATE scheduled_messages SET status='cancelled' WHERE id=? AND status='pending'",
        (int(request.match_info["id"]),),
    )


# --- murojaatlar --------------------------------------------------

async def visible_ticket(request):
    """(murojaat, 'student' | 'staff') — faqat ishtirokchilarga."""
    core, user = ctx(request)
    t = await core.get_ticket(int(request.match_info["id"]))
    if t and t["student_tg_id"] == user.id:
        return t, "student"
    if t and t["staff_tg_id"] == user.id:
        return t, "staff"
    raise forbidden()


async def ticket_list(core, where, param):
    rows = await core.fetch_all(
        f"""SELECT t.id, t.status, t.updated_at, s.full_name AS staff_name, u.full_name AS student_name,
                   (SELECT text FROM ticket_messages m WHERE m.ticket_id=t.id ORDER BY m.id DESC LIMIT 1) AS last
            FROM tickets t JOIN staff s ON s.id=t.staff_id
            LEFT JOIN users u ON u.telegram_id=t.student_tg_id
            WHERE {where} ORDER BY t.status='closed', t.updated_at DESC LIMIT 50""",
        (param,),
    )
    return [
        {
            "id": r["id"], "status": r["status"], "updated_at": r["updated_at"][:16],
            "staff": r["staff_name"], "student": r["student_name"] or "Talaba", "last": (r["last"] or "")[:120],
        }
        for r in rows
    ]


@routes.get("/api/tickets/mine")
async def my_tickets(request):
    core, user = ctx(request)
    return await ticket_list(core, "t.student_tg_id=?", user.id)


@routes.get("/api/tickets")
async def staff_tickets(request):
    core, user = ctx(request)
    staff = await core.get_staff_by_tg(user.id)
    if not staff:
        raise forbidden()
    return await ticket_list(core, "t.staff_id=?", staff["id"])


TICKET_TEXT = "1 dan 3500 belgigacha matn yozing"


@routes.post("/api/tickets")
async def ticket_create(request):
    core, user = ctx(request)
    data = await body(request)
    text = text_field(data, "text", 1, 3500, TICKET_TEXT)
    staff_id = data.get("staff_id")
    if not isinstance(staff_id, int) or not await core.fetch_one(
        "SELECT 1 FROM staff WHERE id=? AND is_active=1", (staff_id,)
    ):
        raise ApiError("Xodimni tanlang")
    ticket_id = await core.create_ticket(user.id, staff_id)
    await core.post_student_message(user, await core.get_ticket(ticket_id), text)
    return {"id": ticket_id}


@routes.get("/api/tickets/{id:\\d+}")
async def ticket_view(request):
    core, _ = ctx(request)
    t, side = await visible_ticket(request)
    rows = await core.fetch_all(
        "SELECT * FROM (SELECT * FROM ticket_messages WHERE ticket_id=? ORDER BY id DESC LIMIT 200) ORDER BY id",
        (t["id"],),
    )
    return {
        "id": t["id"], "status": t["status"], "side": side, "staff": t["staff_name"],
        "messages": [
            {"id": m["id"], "mine": m["sender"] == side, "text": m["text"], "at": m["created_at"][:16]} for m in rows
        ],
    }


@routes.post("/api/tickets/{id:\\d+}/messages")
async def ticket_message(request):
    core, user = ctx(request)
    t, side = await visible_ticket(request)
    if t["status"] == "closed":
        raise ApiError("Bu murojaat yopilgan")
    text = text_field(await body(request), "text", 1, 3500, TICKET_TEXT)
    if side == "student":
        await core.post_student_message(user, t, text)
    else:
        await core.post_staff_answer(t, text)


@routes.post("/api/tickets/{id:\\d+}/close")
async def ticket_close(request):
    core, _ = ctx(request)
    t, side = await visible_ticket(request)
    if side != "staff":
        raise forbidden()
    if t["status"] != "closed":
        await core.finish_ticket(t)


# --- super admin ---------------------------------------------------
# /api/admin/ yo'llarining hammasi middleware da super adminga cheklangan

TABLES = {"coordinator": "coordinators", "staff": "staff"}


async def person(request):
    table = TABLES[request.match_info["kind"]]
    row = await db.fetch_one(f"SELECT * FROM {table} WHERE id=?", (int(request.match_info["id"]),))
    if not row:
        raise ApiError("Topilmadi", 404)
    return table, row


@routes.get("/api/admin/overview")
async def admin_overview(request):
    row = await db.fetch_one(
        """SELECT (SELECT COUNT(*) FROM students) AS students,
                  (SELECT COUNT(*) FROM students WHERE telegram_id IS NOT NULL) AS registered,
                  (SELECT COUNT(*) FROM coordinators WHERE is_active=1)
                    + (SELECT COUNT(*) FROM staff WHERE is_active=1) AS people,
                  (SELECT COUNT(*) FROM users) AS users"""
    )
    return {**dict(row), "pending": await accounts.pending()}


@routes.post("/api/admin/registrations/{id:\\d+}/{verdict:approve|reject}")
async def admin_decide(request):
    core, user = ctx(request)
    await core.decide_registration(user.id, int(request.match_info["id"]), request.match_info["verdict"] == "approve")


@routes.get("/api/admin/students")
async def admin_students(request):
    text = request.query.get("q", "").strip()
    like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = await db.fetch_all(
        """SELECT * FROM students WHERE student_id LIKE :q ESCAPE '\\' OR full_name LIKE :q ESCAPE '\\'
               OR group_name LIKE :q ESCAPE '\\' OR phone LIKE :q ESCAPE '\\'
           ORDER BY full_name LIMIT 100""",
        {"q": like},
    )
    return [
        {
            "id": s["id"], "student_id": s["student_id"], "full_name": s["full_name"], "faculty": s["faculty"],
            "group_name": s["group_name"], "phone": s["phone"] and "+" + s["phone"], "linked": bool(s["telegram_id"]),
        }
        for s in rows
    ]


@routes.post("/api/admin/students")
async def admin_student_save(request):
    _, user = ctx(request)
    data = await body(request)
    status = await accounts.upsert_student(data)
    if status == "skipped":
        raise ApiError("Talaba ID, ism yoki telefon noto'g'ri")
    await db.audit(user.id, f"Talaba saqlandi: ID {accounts.clean_id(data.get('student_id'))}")


@routes.post("/api/admin/students/import")
async def admin_import(request):
    _, user = ctx(request)
    field = (await request.post()).get("file")
    if not isinstance(field, web.FileField):
        raise ApiError("CSV faylni tanlang")
    result = await accounts.import_csv(field.file.read())
    await db.audit(
        user.id, f"CSV yuklandi: {result['added']} yangi, {result['updated']} yangilangan, {result['skipped']} xato"
    )
    return result


@routes.post("/api/admin/students/{id:\\d+}/{action:unlink|delete}")
async def admin_student_action(request):
    core, user = ctx(request)
    row = await db.fetch_one("SELECT * FROM students WHERE id=?", (int(request.match_info["id"]),))
    if not row:
        raise ApiError("Topilmadi", 404)
    if request.match_info["action"] == "unlink":
        await db.execute("UPDATE students SET telegram_id=NULL, registered_at=NULL WHERE id=?", (row["id"],))
        await db.audit(user.id, f"Telegram uzildi: ID {row['student_id']}")
    elif row["telegram_id"]:
        raise ApiError("Avval Telegram akkauntini uzing")
    else:
        await db.execute("DELETE FROM students WHERE id=?", (row["id"],))
        await db.audit(user.id, f"Bazadan o'chirildi: ID {row['student_id']}")


@routes.get("/api/admin/people")
async def admin_people(request):
    core, _ = ctx(request)
    common = lambda r, kind: {  # noqa: E731
        "id": r["id"], "kind": kind, "name": r["full_name"], "code": r["invite_code"],
        "linked": bool(r["telegram_id"]), "active": bool(r["is_active"]),
    }
    return {
        "positions": core.POSITIONS,
        "items": [
            {**common(r, "coordinator"), "title": r["direction"], "is_admin": bool(r["is_admin"])}
            for r in await db.fetch_all("SELECT * FROM coordinators ORDER BY full_name")
        ] + [
            {**common(r, "staff"), "title": core.POSITIONS.get(r["position"], r["position"]), "position": r["position"]}
            for r in await db.fetch_all("SELECT * FROM staff ORDER BY full_name")
        ],
    }


@routes.post("/api/admin/people")
async def admin_person_add(request):
    core, user = ctx(request)
    data = await body(request)
    name = text_field(data, "name", 3, 100, "Ism va familiyani to'liq yozing")
    code, login = core.new_code(), "u" + core.new_code().lower()
    if data.get("role") == "coordinator":
        direction = text_field(data, "direction", 3, 100, "Yo'nalishni yozing")
        await db.execute(
            "INSERT INTO coordinators(login, full_name, direction, coord_key, invite_code) VALUES (?,?,?,?,?)",
            (login, name, direction, login, code),
        )
    else:
        if data.get("role") not in core.POSITIONS or data.get("faculty") not in FACULTIES:
            raise ApiError("Rol va fakultetni tanlang")
        phone = text_field(data, "phone", 0, 30, "Telefon noto'g'ri")
        email = text_field(data, "email", 0, 100, "Email noto'g'ri")
        await db.execute(
            """INSERT INTO staff(position, full_name, login, invite_code, phone, email, faculty)
               VALUES (?,?,?,?,?,?,?)""",
            (data["role"], name, login, code, phone, email, data["faculty"]),
        )
    await db.audit(user.id, f"Qo'shildi: {name}")
    return {"code": code}


@routes.post("/api/admin/people/{kind:coordinator|staff}/{id:\\d+}/code")
async def admin_person_code(request):
    core, user = ctx(request)
    table, row = await person(request)
    code = await core.renew_code(table, row["id"])
    await db.audit(user.id, f"Yangi kod: {row['full_name']}")
    return {"code": code}


@routes.post("/api/admin/people/{kind:coordinator|staff}/{id:\\d+}/active")
async def admin_person_active(request):
    core, user = ctx(request)
    table, row = await person(request)
    active = bool((await body(request)).get("value"))
    if not active:
        await core.renew_code(table, row["id"])  # eski kod va akkaunt darhol ishdan chiqadi
    await db.execute(f"UPDATE {table} SET is_active=? WHERE id=?", (int(active), row["id"]))
    await db.audit(user.id, f"{'Yoqildi' if active else 'Bloklandi'}: {row['full_name']}")


@routes.post("/api/admin/people/{kind:coordinator}/{id:\\d+}/admin")
async def admin_person_admin(request):
    _, user = ctx(request)
    _, row = await person(request)
    value = bool((await body(request)).get("value"))
    await db.execute("UPDATE coordinators SET is_admin=? WHERE id=?", (int(value), row["id"]))
    await db.audit(user.id, f"Admin huquqi {'berildi' if value else 'olindi'}: {row['full_name']}")


@routes.get("/api/admin/log")
async def admin_log(request):
    rows = await db.fetch_all(
        """SELECT l.action, l.created_at, u.full_name FROM audit_log l
           LEFT JOIN users u ON u.telegram_id=l.actor_id ORDER BY l.id DESC LIMIT 100"""
    )
    return [{"action": r["action"], "at": r["created_at"][:16], "who": r["full_name"] or "Super admin"} for r in rows]


# --- ishga tushirish ----------------------------------------------

def create_app(core) -> web.Application:
    app = web.Application(middlewares=[api_middleware], client_max_size=MAX_FILE + 1024 * 1024)
    app[CORE] = core
    app.add_routes(routes)
    return app


async def start(core, host, port) -> web.AppRunner:
    runner = web.AppRunner(create_app(core), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    logging.info("Mini App serveri: http://%s:%s", host, port)
    return runner
