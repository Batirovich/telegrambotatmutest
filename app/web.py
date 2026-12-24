"""Mini App va kompyuter paneli uchun web-server: statik sahifa va JSON API."""
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from aiogram import types
from aiogram.exceptions import TelegramAPIError
from aiogram.utils.auth_widget import check_signature
from aiogram.utils.web_app import safe_parse_webapp_init_data
from aiohttp import web

from . import applications, broadcasts, config, conversations, db, limits, notify, people, students
from .students import UserError

STATIC = Path(__file__).parent.parent / "static"
MAX_FILE = 10 * 1024 * 1024
INIT_AGE = timedelta(hours=24)
SESSION_SECONDS = 12 * 3600
COOKIE = "atmu_session"
PUBLIC = {"/api/me", "/api/register", "/api/login"}
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' https://telegram.org; frame-src https://oauth.telegram.org; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'self' https://*.telegram.org"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cache-Control": "no-cache",
}
routes = web.RouteTableDef()


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def forbidden():
    return ApiError("Ruxsat yo'q", 403)


# --- kim so'rayapti -----------------------------------------------

def _sign(text) -> str:
    key = hashlib.sha256(b"atmu-session:" + config.TOKEN.encode()).digest()
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()


def make_session(uid) -> str:
    text = f"{uid}.{int(time.time()) + SESSION_SECONDS}"
    return f"{text}.{_sign(text)}"


def read_session(value) -> int | None:
    try:
        uid, expires, signature = value.split(".")
        if hmac.compare_digest(signature, _sign(f"{uid}.{expires}")) and int(expires) > time.time():
            return int(uid)
    except ValueError:
        pass
    return None


async def current_user(request) -> types.User:
    """Mini App imzosi yoki brauzer sessiyasi. Ikkalasi ham faqat Telegram orqali olinadi."""
    scheme, _, init_data = request.headers.get("Authorization", "").partition(" ")
    if scheme == "tma" and init_data:
        try:
            data = safe_parse_webapp_init_data(config.TOKEN, init_data)
        except ValueError:
            data = None
        if not data or not data.user:
            raise ApiError("Ilovani Telegram ichidan oching.", 401)
        if datetime.now(timezone.utc) - data.auth_date > INIT_AGE:
            raise ApiError("Sessiya eskirgan. Ilovani yopib, qaytadan oching.", 401)
        u = data.user
        return types.User(id=u.id, is_bot=False, first_name=u.first_name, last_name=u.last_name, username=u.username)
    uid = read_session(request.cookies.get(COOKIE, ""))
    if not uid:
        raise ApiError("Kirish kerak", 401)
    # Cookie bilan kelgan o'zgartirish faqat o'z sahifamizdan qabul qilinadi
    if request.method != "GET" and urlsplit(request.headers.get("Origin", "")).netloc != urlsplit(config.WEBAPP_URL).netloc:
        raise forbidden()
    row = await db.fetch_one("SELECT * FROM users WHERE telegram_id=?", (uid,))
    if not row:
        raise ApiError("Kirish kerak", 401)
    return types.User(id=uid, is_bot=False, first_name=row["full_name"] or "Foydalanuvchi", username=row["username"])


@web.middleware
async def middleware(request, handler):
    if not request.path.startswith("/api/"):
        try:
            response = await handler(request)
        except web.HTTPException as e:
            e.headers.update(HEADERS)
            raise
        response.headers.update(HEADERS)
        return response
    try:
        user = await current_user(request)
        limit(request, "any", user.id)
        acc = await people.access(user.id)
        request["user"], request["acc"] = user, acc
        if request.path.startswith("/api/admin/") and not acc.is_super:
            raise forbidden()
        if request.path not in PUBLIC and not acc.registered:
            raise ApiError("Avval ro'yxatdan o'ting", 403)
        result = await handler(request)
        return web.json_response(result if result is not None else {"ok": True}, headers={"Cache-Control": "no-store"})
    except UserError as e:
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


def limit(request, action, uid=None):
    if not limits.allow(action, uid or request["user"].id):
        raise ApiError("Juda ko'p so'rov. Birozdan keyin urinib ko'ring.", 429)


# --- yordamchilar -------------------------------------------------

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


def desk(request):
    if not request["acc"].has_desk:
        raise forbidden()
    return request["acc"]


def path_id(request) -> int:
    return int(request.match_info["id"])


async def upload(request, data, caption):
    """Faylni foydalanuvchining o'z chatiga yuborib, Telegram file_id sini oladi."""
    field = data.get("file")
    if not isinstance(field, web.FileField):
        return None, None
    content = field.file.read()
    if not content:
        return None, None
    if len(content) > MAX_FILE:
        raise ApiError("Fayl 10 MB dan oshmasligi kerak.")
    limit(request, "file")
    uid = request["user"].id
    file = types.BufferedInputFile(content, filename=field.filename or "fayl")
    try:
        if field.content_type in ("image/jpeg", "image/png"):
            sent = await notify.bot.send_photo(uid, file, caption=caption)
            return sent.photo[-1].file_id, "photo"
        sent = await notify.bot.send_document(uid, file, caption=caption)
        return sent.document.file_id, "document"
    except TelegramAPIError:
        raise ApiError("Fayl yuborilmadi. Avval botga /start yuboring yoki boshqa fayl tanlang.")


async def csv_upload(request) -> bytes:
    field = (await request.post()).get("file")
    if not isinstance(field, web.FileField):
        raise ApiError("CSV faylni tanlang")
    return field.file.read()


# --- sahifa va brauzerdan kirish ----------------------------------

@routes.get("/")
async def index(request):
    return web.FileResponse(STATIC / "index.html")


@routes.get("/{name:app\\.js|style\\.css}")
async def asset(request):
    return web.FileResponse(STATIC / request.match_info["name"])


@routes.get("/health")
async def health(request):
    await db.fetch_one("SELECT 1")
    return web.Response(text="ok")


@routes.get("/login-info")
async def login_info(request):
    return web.json_response({"bot": (await notify.bot.me()).username})


@routes.get("/auth/telegram")
async def telegram_login(request):
    """Telegram Login Widget shu manzilga imzolangan ma'lumot bilan qaytaradi."""
    data = dict(request.query)
    signature = data.pop("hash", "")
    try:
        fresh = 0 <= time.time() - int(data["auth_date"]) + 60 < 660
        uid = int(data["id"])
        valid = fresh and check_signature(config.TOKEN, signature, **data)
    except (KeyError, ValueError):
        valid = False
    if not valid:
        raise web.HTTPForbidden(text="Kirish tasdiqlanmadi. Qaytadan urinib ko'ring.")
    await people.upsert_user(types.User(id=uid, is_bot=False, first_name=data.get("first_name") or "Foydalanuvchi",
                                        last_name=data.get("last_name"), username=data.get("username")))
    response = web.HTTPFound("/")
    response.set_cookie(COOKIE, make_session(uid), max_age=SESSION_SECONDS, httponly=True, secure=True, samesite="Lax")
    raise response


@routes.post("/auth/exit")
async def browser_exit(request):
    response = web.json_response({"ok": True})
    response.del_cookie(COOKIE)
    return response


# --- profil -------------------------------------------------------

@routes.get("/api/me")
async def me(request):
    user, acc = request["user"], request["acc"]
    await people.upsert_user(user)
    phone = await students.get_phone(user.id)
    waiting = await students.registration(user.id)
    s, p = acc.student, acc.person
    return {
        "name": user.full_name,
        "phone": phone and "+" + phone,
        "is_super": acc.is_super,
        "is_admin": acc.is_full_admin,
        "desk": acc.has_desk,
        "staff": acc.is_staff,
        "registered": acc.registered,
        "registration": waiting and waiting["status"],
        "student": s and {
            "name": s["full_name"], "student_id": s["student_id"], "group": s["group_name"],
            "faculty": config.FACULTIES.get(s["faculty"], s["faculty"]),
        },
        "person": p and {
            "name": p["full_name"], "is_busy": bool(p["is_busy"]), "coordinator": bool(acc.coord_keys),
            "roles": [people.role_title(r) for r in acc.roles],
        },
    }


@routes.post("/api/register")
async def register(request):
    limit(request, "register")
    user, data = request["user"], await body(request)
    before = await students.registration(user.id)
    status = await students.register(user.id, data.get("student_id"), data.get("full_name"))
    if status == "pending" and not (before and before["status"] == "pending"):
        r = await students.registration(user.id)
        await notify.supers(f"🆕 Ro'yxatdan o'tish so'rovi\n👤 {r['full_name']}\n🎓 ID: {r['student_id']}")
    return {"status": status}


@routes.post("/api/login")
async def login(request):
    limit(request, "login")
    row = await people.login(request["user"], text_field(await body(request), "code", 1, 64, "Kodni kiriting"))
    await db.audit(request["user"].id, f"Kod bilan kirdi: {row['full_name']}")


@routes.post("/api/logout")
async def logout(request):
    await people.logout(request["user"].id)


@routes.post("/api/busy")
async def busy(request):
    if not request["acc"].coord_keys:
        raise forbidden()
    await db.execute("UPDATE people SET is_busy=? WHERE telegram_id=?",
                     (int(bool((await body(request)).get("busy"))), request["user"].id))


@routes.get("/api/directory")
async def directory(request):
    return {
        "faculties": config.FACULTIES,
        "coordinators": [{"key": c["coord_key"], "name": c["full_name"], "role": c["direction"]}
                         for c in await people.coordinators()],
        "staff": await people.staff(),
    }


# --- ko'p so'raladigan savollar -----------------------------------

@routes.get("/api/faq")
async def faq(request):
    return [{"id": r["id"], "question": r["question"], "answer": r["answer"]}
            for r in await db.fetch_all("SELECT * FROM faq ORDER BY id")]


@routes.post("/api/faq")
async def faq_save(request):
    if not request["acc"].is_full_admin:
        raise forbidden()
    data = await body(request)
    question = text_field(data, "question", 3, 200, "Savolni yozing (200 belgigacha)")
    answer = text_field(data, "answer", 3, 2000, "Javobni yozing (2000 belgigacha)")
    if str(data.get("id") or "").isdigit():
        await db.execute("UPDATE faq SET question=?, answer=? WHERE id=?", (question, answer, int(data["id"])))
    else:
        await db.execute("INSERT INTO faq(question, answer, created_at) VALUES (?,?,?)", (question, answer, db.now_str()))
    await db.audit(request["user"].id, f"Savol saqlandi: {question}")


@routes.post("/api/faq/{id:\\d+}/delete")
async def faq_delete(request):
    if not request["acc"].is_full_admin:
        raise forbidden()
    await db.execute("DELETE FROM faq WHERE id=?", (path_id(request),))
    await db.audit(request["user"].id, "Savol o'chirildi")


# --- arizalar -----------------------------------------------------

def application_json(a):
    return {"id": a["id"], "code": applications.code(a), "direction": a["direction"], "note": a["message_text"],
            "status": a["status"], "reply": a["reply_text"], "created_at": a["created_at"][:16]}


@routes.get("/api/applications/mine")
async def my_applications(request):
    rows = await db.fetch_all("SELECT * FROM applications WHERE student_tg_id=? ORDER BY id DESC LIMIT 50",
                              (request["user"].id,))
    return [application_json(a) for a in rows]


@routes.get("/api/applications/mine/{id:\\d+}")
async def my_application(request):
    a = await db.fetch_one("SELECT * FROM applications WHERE id=? AND student_tg_id=?",
                           (path_id(request), request["user"].id))
    if not a:
        raise forbidden()
    return {**application_json(a), "replies": await applications.replies(a["id"])}


@routes.post("/api/applications")
async def apply(request):
    data = await request.post()
    note = text_field(data, "note", 3, 3000, "Ariza matnini yozing (3000 belgigacha)")
    key = data.get("coord_key")
    if not isinstance(key, str) or not await people.coordinator(key):
        raise ApiError("Koordinatorni tanlang")
    limit(request, "apply")
    file_id, file_type = await upload(request, data, "📎 Arizangizga biriktirilgan fayl")
    code, is_busy = await applications.create(request["acc"], key, note, file_id, file_type)
    return {"code": code, "busy": is_busy}


@routes.get("/api/applications")
async def application_list(request):
    acc, q = desk(request), request.query
    status = q.get("status") if q.get("status") in applications.STATUSES else "wait"
    page = int(q["page"]) if q.get("page", "").isdecimal() and len(q["page"]) < 7 else 0
    counts, rows = await applications.search(acc, status, q.get("q", "").strip()[:100], page)
    return {"counts": counts, "page": page, "size": 50, "items": [
        {**application_json(a), "name": a["student_name"], "phone": a["phone"], "student_id": a["student_id"],
         "group": a["group_name"], "has_file": bool(a["file_id"])} for a in rows]}


@routes.get("/api/applications/{id:\\d+}")
async def application_view(request):
    a = await applications.visible(desk(request), path_id(request))
    return {"replies": await applications.replies(a["id"]), "quick": applications.QUICK}


@routes.post("/api/applications/{id:\\d+}/reply")
async def application_reply(request):
    acc, data = desk(request), await body(request)
    limit(request, "message")
    if data.get("key"):
        return await applications.quick_reply(acc, path_id(request), str(data["key"]))
    text = text_field(data, "text", 1, 2000, "Javobni yozing (2000 belgigacha)")
    await applications.reply(acc, path_id(request), text, applications.STATUSES.get(data.get("status")))


@routes.post("/api/applications/{id:\\d+}/file")
async def application_file(request):
    a = await applications.visible(desk(request), path_id(request))
    if not a["file_id"]:
        raise ApiError("Fayl biriktirilmagan")
    limit(request, "file")
    try:
        await notify.send_file(request["user"].id, a["file_id"], a["file_type"], caption=applications.code(a))
    except TelegramAPIError:
        raise ApiError("Faylni yuborib bo'lmadi. Avval botga /start yuboring.")


@routes.post("/api/export")
async def export(request):
    acc = desk(request)
    limit(request, "file")
    try:
        await notify.bot.send_document(acc.uid, await applications.export(acc), caption="📥 Arizalar ro‘yxati (CSV)")
    except TelegramAPIError:
        raise ApiError("Faylni yuborib bo'lmadi. Avval botga /start yuboring.")
    await db.audit(acc.uid, "Arizalar CSV ga eksport qilindi")


@routes.get("/api/stats")
async def stats(request):
    result = await applications.stats(desk(request))
    row = await db.fetch_one("SELECT COUNT(*) AS n FROM students WHERE telegram_id IS NOT NULL")
    return {**result, "students": row["n"]}


# --- e'lonlar -----------------------------------------------------

@routes.get("/api/broadcasts")
async def broadcast_list(request):
    acc = desk(request)
    where, params = ("1=1", ()) if acc.is_full_admin else ("created_by=?", (acc.uid,))
    rows = await db.fetch_all(
        f"""SELECT * FROM scheduled_messages WHERE status!='cancelled' AND {where}
            ORDER BY status NOT IN ('pending','sending'), id DESC LIMIT 50""", params)
    return {"targets": await broadcasts.targets(acc), "items": [
        {"id": r["id"], "text": r["text"] or "[rasm]", "send_at": r["send_at"][:16], "repeat": broadcasts.REPEAT[r["repeat"]],
         "target": await broadcasts.label(r["target"]), "status": r["status"], "sent": r["sent_count"],
         "failed": r["fail_count"]} for r in rows]}


@routes.post("/api/broadcasts")
async def broadcast_add(request):
    acc, data = desk(request), await request.post()
    has_file = isinstance(data.get("file"), web.FileField) and bool(data["file"].filename)
    size = 1024 if has_file else 4096
    text = text_field(data, "text", 0 if has_file else 1, size, f"E'lon matnini yozing ({size} belgigacha)")
    btn_text = text_field(data, "btn_text", 0, 64, "Tugma matni 64 belgidan oshmasligi kerak") or None
    btn_url = text_field(data, "btn_url", 0, 2000, "Havola juda uzun") or None
    if bool(btn_text) != bool(btn_url):
        raise ApiError("Tugma uchun matn va havolani birga kiriting")
    if btn_url and not btn_url.startswith(("http://", "https://", "tg://")):
        raise ApiError("Havola http:// yoki https:// bilan boshlanishi kerak")
    repeat = data.get("repeat") or "once"
    if data.get("target") not in await broadcasts.targets(acc) or repeat not in broadcasts.REPEAT:
        raise ApiError("Bu auditoriyaga e'lon yuborib bo'lmaydi", 403)
    send_at = None
    if data.get("send_at"):
        try:
            when = datetime.strptime(data["send_at"], "%Y-%m-%dT%H:%M").replace(tzinfo=config.TZ)
        except (ValueError, TypeError):
            raise ApiError("Sana va vaqt noto'g'ri")
        if when <= datetime.now(config.TZ):
            raise ApiError("Vaqt kelajakda bo'lishi kerak")
        send_at = when.strftime(config.FMT)
    limit(request, "broadcast")
    photo, kind = await upload(request, data, "🖼 E'lon rasmi")
    if photo and kind != "photo":
        raise ApiError("E'longa faqat JPG yoki PNG rasm qo'shish mumkin")
    await broadcasts.add(acc.uid, {"text": text, "photo": photo, "btn_text": btn_text, "btn_url": btn_url,
                                   "target": data["target"], "send_at": send_at, "repeat": repeat})
    await db.audit(acc.uid, f"E'lon: {await broadcasts.label(data['target'])}")


@routes.post("/api/broadcasts/{id:\\d+}/cancel")
async def broadcast_cancel(request):
    acc = desk(request)
    own, params = ("", ()) if acc.is_full_admin else (" AND created_by=?", (acc.uid,))
    if not await db.execute_count(
        f"UPDATE scheduled_messages SET status='cancelled' WHERE id=? AND status='pending'{own}", (path_id(request), *params)
    ):
        raise ApiError("E'lon topilmadi yoki yuborib bo'lingan")
    await db.audit(acc.uid, f"E'lon bekor qilindi: #{path_id(request)}")


# --- suhbatlar ----------------------------------------------------

@routes.get("/api/tickets/mine")
async def my_conversations(request):
    return await conversations.listing("c.student_tg_id=?", request["user"].id)


@routes.get("/api/tickets")
async def staff_conversations(request):
    if not request["acc"].is_staff:
        raise forbidden()
    return await conversations.listing("c.person_id=?", request["acc"].person["id"])


@routes.post("/api/tickets")
async def conversation_add(request):
    data = await body(request)
    text = text_field(data, "text", 1, 3500, "1 dan 3500 belgigacha matn yozing")
    if data.get("staff_id") not in [s["id"] for s in await people.staff()]:
        raise ApiError("Xodimni tanlang")
    limit(request, "conversation")
    return {"id": await conversations.create(request["acc"], data["staff_id"], text)}


@routes.get("/api/tickets/{id:\\d+}")
async def conversation_view(request):
    c, side = await conversations.participant(request["user"].id, path_id(request))
    rows = await db.fetch_all(
        "SELECT * FROM (SELECT * FROM conversation_messages WHERE conversation_id=? ORDER BY id DESC LIMIT 200) ORDER BY id",
        (c["id"],))
    return {"id": c["id"], "status": c["status"], "side": side, "messages": [
        {"id": m["id"], "mine": m["sender"] == side, "text": m["text"], "at": m["created_at"][:16]} for m in rows]}


@routes.post("/api/tickets/{id:\\d+}/messages")
async def conversation_post(request):
    text = text_field(await body(request), "text", 1, 3500, "1 dan 3500 belgigacha matn yozing")
    limit(request, "message")
    await conversations.post(request["acc"], path_id(request), text)


@routes.post("/api/tickets/{id:\\d+}/close")
async def conversation_close(request):
    await conversations.close(request["user"].id, path_id(request))


# --- super admin (middleware faqat super adminni o'tkazadi) -------

@routes.get("/api/admin/overview")
async def admin_overview(request):
    row = await db.fetch_one(
        """SELECT (SELECT COUNT(*) FROM students) AS students,
                  (SELECT COUNT(*) FROM students WHERE telegram_id IS NOT NULL) AS registered,
                  (SELECT COUNT(*) FROM people WHERE is_active=1) AS people,
                  (SELECT COUNT(*) FROM people WHERE telegram_id IS NOT NULL) AS linked""")
    return {**dict(row), "pending": await students.pending()}


@routes.post("/api/admin/registrations/{id:\\d+}/{verdict:approve|reject}")
async def admin_decide(request):
    ok = request.match_info["verdict"] == "approve"
    r = await students.decide(path_id(request), ok)
    await db.audit(request["user"].id, f"{'Tasdiqladi' if ok else 'Rad etdi'}: {r['full_name']}, ID {r['student_id']}")
    await notify.send(r["telegram_id"], "✅ Hisobingiz tasdiqlandi. Endi portaldan foydalanishingiz mumkin." if ok else
                      "❌ So'rovingiz rad etildi. Ma'lumotlaringizni tekshirib, qaytadan yuboring.")


@routes.get("/api/admin/students")
async def admin_students(request):
    text = applications.like(request.query.get("q", "").strip()[:100])
    rows = await db.fetch_all(
        """SELECT * FROM students WHERE student_id LIKE :q ESCAPE '\\' OR full_name LIKE :q ESCAPE '\\'
               OR group_name LIKE :q ESCAPE '\\' OR phone LIKE :q ESCAPE '\\' ORDER BY full_name LIMIT 100""", {"q": text})
    return [{"id": s["id"], "student_id": s["student_id"], "full_name": s["full_name"], "group_name": s["group_name"],
             "faculty": config.FACULTIES.get(s["faculty"], s["faculty"]), "phone": s["phone"] and "+" + s["phone"],
             "linked": bool(s["telegram_id"])} for s in rows]


@routes.post("/api/admin/students")
async def admin_student_save(request):
    data = await body(request)
    if await students.upsert_student(data) == "skipped":
        raise ApiError("Talaba ID, ism yoki telefon noto'g'ri")
    await db.audit(request["user"].id, f"Talaba saqlandi: ID {students.clean_id(data.get('student_id'))}")


@routes.post("/api/admin/{kind:students|people}/import")
async def admin_import(request):
    kind = request.match_info["kind"]
    result = await (students if kind == "students" else people).import_csv(await csv_upload(request))
    await db.audit(request["user"].id, f"CSV ({'talabalar' if kind == 'students' else 'xodimlar'}): {result['added']} yangi, "
                                       f"{result['updated']} mavjud, {result['skipped']} xato")
    return result


@routes.post("/api/admin/students/{id:\\d+}/{action:unlink|delete}")
async def admin_student_action(request):
    row = await db.fetch_one("SELECT * FROM students WHERE id=?", (path_id(request),))
    if not row:
        raise ApiError("Topilmadi", 404)
    if request.match_info["action"] == "unlink":
        await db.execute("UPDATE students SET telegram_id=NULL, registered_at=NULL WHERE id=?", (row["id"],))
        await db.audit(request["user"].id, f"Telegram uzildi: ID {row['student_id']}")
    elif row["telegram_id"]:
        raise ApiError("Avval Telegram akkauntini uzing")
    else:
        await db.execute("DELETE FROM students WHERE id=?", (row["id"],))
        await db.audit(request["user"].id, f"Bazadan o'chirildi: ID {row['student_id']}")


@routes.get("/api/admin/people")
async def admin_people(request):
    roles = {}
    for r in await db.fetch_all("SELECT * FROM person_roles ORDER BY id"):
        roles.setdefault(r["person_id"], []).append({"id": r["id"], "role": r["role"], "title": people.role_title(r)})
    now = db.now_str()
    return {"roles": config.ROLES, "items": [
        {"id": p["id"], "name": p["full_name"], "roles": roles.get(p["id"], []), "active": bool(p["is_active"]),
         "linked": bool(p["telegram_id"]), "code_until": p["code_hash"] and p["code_expires"] > now and p["code_expires"][:16]}
        for p in await db.fetch_all("SELECT * FROM people ORDER BY full_name")]}


async def person(request):
    row = await db.fetch_one("SELECT * FROM people WHERE id=?", (path_id(request),))
    if not row:
        raise ApiError("Topilmadi", 404)
    return row


@routes.post("/api/admin/people")
async def admin_person_add(request):
    data = await body(request)
    person_id = await people.add_person(data)
    await db.audit(request["user"].id, f"Qo'shildi: {data['full_name']}")
    return {"code": await people.issue_code(person_id), "days": config.CODE_DAYS}


@routes.post("/api/admin/people/{id:\\d+}/code")
async def admin_person_code(request):
    row = await person(request)
    if not row["is_active"]:
        raise ApiError("Avval blokdan chiqaring")
    await db.audit(request["user"].id, f"Yangi kod: {row['full_name']}")
    return {"code": await people.issue_code(row["id"]), "days": config.CODE_DAYS}


@routes.post("/api/admin/people/{id:\\d+}/active")
async def admin_person_active(request):
    row, active = await person(request), bool((await body(request)).get("value"))
    await people.set_active(row["id"], active)
    await db.audit(request["user"].id, f"{'Yoqildi' if active else 'Bloklandi'}: {row['full_name']}")


@routes.post("/api/admin/people/{id:\\d+}/roles")
async def admin_role_add(request):
    row, data = await person(request), await body(request)
    await people.add_role(row["id"], data.get("role"), data.get("direction"), data.get("faculty"))
    await db.audit(request["user"].id, f"Rol berildi: {row['full_name']}, {config.ROLES[data['role']]}")


@routes.post("/api/admin/roles/{id:\\d+}/delete")
async def admin_role_delete(request):
    r = await db.fetch_one("SELECT r.*, p.full_name FROM person_roles r JOIN people p ON p.id=r.person_id WHERE r.id=?",
                           (path_id(request),))
    if not r:
        raise ApiError("Topilmadi", 404)
    await db.execute("DELETE FROM person_roles WHERE id=?", (r["id"],))
    await db.audit(request["user"].id, f"Rol olindi: {r['full_name']}, {people.role_title(r)}")


@routes.get("/api/admin/log")
async def admin_log(request):
    rows = await db.fetch_all(
        """SELECT l.action, l.created_at, l.actor_id, u.full_name FROM audit_log l
           LEFT JOIN users u ON u.telegram_id=l.actor_id ORDER BY l.id DESC LIMIT 200""")
    return [{"action": r["action"], "at": r["created_at"][:16],
             "who": r["full_name"] or ("Tizim" if not r["actor_id"] else str(r["actor_id"]))} for r in rows]


# --- ishga tushirish ----------------------------------------------

def create_app() -> web.Application:
    app = web.Application(middlewares=[middleware], client_max_size=MAX_FILE + 1024 * 1024)
    app.add_routes(routes)
    return app


async def start() -> web.AppRunner:
    runner = web.AppRunner(create_app(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, config.WEB_HOST, config.WEB_PORT).start()
    logging.info("Mini App serveri: http://%s:%s", config.WEB_HOST, config.WEB_PORT)
    return runner
