import asyncio
import csv
import html
import io
import logging
import os
import re
import secrets
import sys
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, F, types
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import accounts
import webapp
from db import TZ, audit, execute, fetch_all, fetch_one, init_db, now_str

TOKEN = os.getenv("BOT_TOKEN", "").strip()
if not TOKEN:
    raise SystemExit("BOT_TOKEN topilmadi. .env.example faylidan .env yarating va tokenni kiriting.")

# Mini App manzili (https). Bo'sh bo'lsa, bot oddiy tugmali rejimda ishlaydi
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
if WEBAPP_URL and not WEBAPP_URL.startswith("https://"):
    raise SystemExit("WEBAPP_URL https:// bilan boshlanishi kerak.")
WEB_HOST = os.getenv("WEB_HOST", "127.0.0.1")
WEB_PORT = int(os.getenv("PORT") or 8080)
ADMIN_KEYS = {"asilbek"}
ADMIN_TG_IDS = {
    int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.isdigit()
}

POSITIONS = {
    "teacher": "O'qituvchi",
    "tutor": "Tyutor / Yetakchi",
    "curator": "Kurator / Registrator",
    "dean": "Dekan",
    "vice_dean": "Prorektor / Zam dekan",
}

logging.basicConfig(level=logging.INFO)
bot = Bot(TOKEN)
dp = Dispatcher(storage=MemoryStorage())
esc = html.escape

# ---------------------------------------------------------
# KOORDINATORLAR BAZASI
# ---------------------------------------------------------
COORDINATORS_DB = {
    "zaxro": {"name": "Zaxro", "role": "Ijodkor yoshlar koordinatori"},
    "shaxina": {"name": "Shaxina", "role": "Besh tashabbus koordinatori"},
    "sevinch_qizlar": {"name": "Sevinch", "role": "Talaba qizlar koordinatori"},
    "intizor": {"name": "Intizor", "role": "Iqtidorli talabalar (Yerqo‘rg‘on) koordinatori"},
    "afsona": {"name": "Afsona", "role": "Talaba qizlar koordinatori"},
    "farangiz": {"name": "Farangiz", "role": "Ta'lim va ilm-fan koordinatori"},
    "olimjon": {"name": "Olimjon", "role": "Mehnat jamoasi koordinatori"},
    "alijon": {"name": "Alijon", "role": "Ma'naviy va ma'rifiy ishlar (intellektual loyihalar) koordinatori"},
    "dilnura": {"name": "Dilnura", "role": "Tashkiliy nazorat va talabalar bilan ishlash koordinatori"},
    "timur": {"name": "Timur", "role": "Kibersport koordinatori"},
    "mushtariy": {"name": "Mushtariy", "role": "Volontyorlik koordinatori"},
    "ro'zimurod": {"name": "Ro'zimurod", "role": "Besh tashabbus koordinatori"},
    "husniddin": {"name": "Hazratqulov Husniddin", "role": "Volontyorlik koordinatori"},
    "kamronbek": {"name": "Xudayqulov Kamronbek", "role": "Tadbirkorlik va innovatsion g'oyalar koordinatori"},
    "dilnura_iqtidorli": {"name": "Raxmatova Dilnura", "role": "Iqtidorli talabalar koordinatori"},
    "oqiljon": {"name": "Qurbonov Oqiljon", "role": "Intellektual loyihalar koordinatori"},
    "murodbek": {"name": "Murodbek", "role": "Mehnat jamoasi koordinatori"},
    "nurbek": {"name": "Nurbek", "role": "Mehnat jamoasi koordinatori"},
    "faxriddin": {"name": "Faxriddin", "role": "Matbuot kotibi"},
    "quvonch": {"name": "Quvonch", "role": "Matbuot kotibi"},
    "zarnigor": {"name": "Saydullayeva Zarnigor", "role": "Talaba qizlar koordinatori"},
    "aziza": {"name": "Aziza", "role": "Qizlar ovozi koordinatori"},
    "feruza": {"name": "Feruza", "role": "Vatanparvar koordinatori"},
    "rushana": {"name": "Bekmurodova Rushana", "role": "Vatanparvar koordinatori"},
    "barno": {"name": "Barno", "role": "Qizlar sardori"},
    "sumbila": {"name": "Sumbila", "role": "Qizlar ovozi koordinatori"},
    "mahliyo": {"name": "Xolmamatova Mahliyo", "role": "Vatanparvar koordinatori"},
    "sardor": {"name": "Sardor", "role": "Intellektual loyihalar koordinatori"},
    "asilbek": {"name": "Maxmudov Asilbek", "role": "Koordinatorlar sardori"},
    "fotima": {"name": "Fotima", "role": "Iqtidorli talabalar koordinatori"},
    "gulasal": {"name": "Xoliyorova Gulasal", "role": "Intellektual loyihalar koordinatori"},
    "sevinch": {"name": "Sevinch", "role": "Ijodkor yoshlar koordinatori"},
    "aziza_talaba": {"name": "Aziza", "role": "Talaba qizlar koordinatori"},
    "gulasal_iqtidorli": {"name": "Gulasal", "role": "Iqtidorli talabalar koordinatori"},
}

# ---------------------------------------------------------
# RAHBARIYAT VA FAKULTET RAXBARLARI BAZASI
# ---------------------------------------------------------
STAFF_INITIAL_DATA = [
    {"login": "shamiljon123", "name": "Rustamov Shamiljon Xasanovich", "position": "dean", "phone": "+998 91 962 01 01", "email": "shamiljon1988@gmail.com", "faculty": "it"},
    {"login": "muzaffar123", "name": "Ochilov Muzaffar Rayimberdiyevich", "position": "curator", "phone": "+998 90 607 80 50", "email": "", "faculty": "it"},
    {"login": "husan123", "name": "Naimov Husan Asqarovich", "position": "curator", "phone": "+998 98 888 89 92", "email": "", "faculty": "it"},
    {"login": "azamat123", "name": "Xayriddinov Azamat Botirovich", "position": "vice_dean", "phone": "+998-75-230-09-02", "email": "xayriddinov@atmu.uz", "faculty": "it"},
    {"login": "bekzod123", "name": "Axmedov Bekzod Abdirahmonovich", "position": "vice_dean", "phone": "+998-75-230-09-01", "email": "b.ahmedov@atmu.uz", "faculty": "it"},
    {"login": "abdimalik123", "name": "Berdiyev Abdimalik Hakimovich", "position": "vice_dean", "phone": "+998-99-204-05-75", "email": "a.berdiyev@atmu.uz", "faculty": "it"},
    {"login": "shaxrux123", "name": "Raxmanov Shaxrux Tojiddinovich", "position": "vice_dean", "phone": "+998-99-223-66-66", "email": "sh.raxmanov@atmu.uz", "faculty": "it"},
    {"login": "bobir123", "name": "Hamroyev Bobir Shoyimovich", "position": "vice_dean", "phone": "+998 55 404 55 55", "email": "hosilov@atmu.uz", "faculty": "it"},
    {"login": "gulom123", "name": "Karomov G‘ulom Xamitovich", "position": "dean", "phone": "+998 97 456 91 19", "email": "karomovgulom@gmail.com", "faculty": "social"},
    {"login": "shamsiddin123", "name": "Xasanov Shamsiddin Xafizovich", "position": "curator", "phone": "+998 77 237 14 06", "email": "", "faculty": "social"},
    {"login": "sherzod123", "name": "Normatov Sherzod Mirzayevich", "position": "curator", "phone": "+998 93 930 79 30", "email": "", "faculty": "social"},
    {"login": "tolqin123", "name": "Andoqulov To‘lqin Xolmirza o‘g‘li", "position": "curator", "phone": "+998 98 777 05 28", "email": "", "faculty": "social"},
    {"login": "erkinjon123", "name": "Islomov Erkinjon Odiljonovich", "position": "tutor", "phone": "+998 91 464 10 20", "email": "", "faculty": "it"},
]

TARGET_ROLE = {"teachers": "teacher", "staff": "staff", "coordinators": "coordinator"}
TARGET_NAMES = {"all": "Hamma", "students": "Talabalar", "teachers": "O'qituvchilar", "staff": "Xodimlar", "coordinators": "Koordinatorlar"}
REPEAT_NAMES = {"once": "bir marta", "daily": "har kuni", "weekly": "har hafta"}

QUICK_REPLIES = {
    "accepted": "✅ Qabul qilindi",
    "info": "ℹ️ Qo‘shimcha ma’lumot kerak",
    "deanery": "🏛 Dekanatga yo‘naltirildi",
    "solved": "✔️ Hal qilindi",
}


def new_code() -> str:
    return secrets.token_hex(6).upper()


async def seed_coordinators():
    for key, info in COORDINATORS_DB.items():
        login = f"{key}123".lower()
        if await fetch_one("SELECT 1 FROM coordinators WHERE login=?", (login,)):
            continue
        await execute(
            "INSERT INTO coordinators(login, full_name, direction, coord_key, is_admin) VALUES (?,?,?,?,?)",
            (login, info["name"], info["role"], key, int(key in ADMIN_KEYS)),
        )
    for row in await fetch_all("SELECT id FROM coordinators WHERE invite_code IS NULL"):
        await execute("UPDATE coordinators SET invite_code=? WHERE id=?", (new_code(), row["id"]))


async def seed_staff():
    for item in STAFF_INITIAL_DATA:
        if await fetch_one("SELECT 1 FROM staff WHERE login=?", (item["login"],)):
            continue
        code = new_code()
        faculty = item.get("faculty", "it")
        await execute(
            "INSERT INTO staff(position, full_name, login, invite_code, phone, email, faculty) VALUES (?,?,?,?,?,?,?)",
            (item["position"], item["name"], item["login"], code, item["phone"], item["email"], faculty),
        )


async def upsert_user(u: types.User):
    await execute(
        """INSERT INTO users(telegram_id, full_name, username, created_at) VALUES (?,?,?,?)
           ON CONFLICT(telegram_id) DO UPDATE SET full_name=excluded.full_name, username=excluded.username""",
        (u.id, u.full_name, u.username, now_str()),
    )


async def set_role(tg_id, role):
    await execute("UPDATE users SET role=? WHERE telegram_id=?", (role, tg_id))


async def audience(target):
    if target == "all":
        rows = await fetch_all("SELECT telegram_id FROM users")
    elif target == "students":
        rows = await fetch_all("SELECT telegram_id FROM students WHERE telegram_id IS NOT NULL")
    else:
        rows = await fetch_all("SELECT telegram_id FROM users WHERE role=?", (TARGET_ROLE[target],))
    return [r["telegram_id"] for r in rows]


async def get_coordinator_by_tg(tg_id):
    row = await fetch_one("SELECT * FROM coordinators WHERE telegram_id=? AND is_active=1", (tg_id,))
    if row is None and tg_id in ADMIN_TG_IDS:
        return {
            "id": 0,
            "full_name": "Administrator",
            "direction": "Admin",
            "coord_key": None,
            "is_admin": 1,
            "is_busy": 0,
            "telegram_id": tg_id,
        }
    return row


APPLICATIONS = """SELECT a.*, s.student_id, s.group_name FROM applications a
                  LEFT JOIN students s ON s.telegram_id=a.student_tg_id"""


async def applications_for(coord):
    if coord["is_admin"]:
        return await fetch_all(f"{APPLICATIONS} ORDER BY a.id DESC")
    return await fetch_all(f"{APPLICATIONS} WHERE a.coord_key=? ORDER BY a.id DESC", (coord["coord_key"],))


async def active_coordinators():
    return await fetch_all("SELECT * FROM coordinators WHERE is_active=1 AND coord_key IS NOT NULL ORDER BY id")


async def coordinator_by_key(key):
    return await fetch_one("SELECT * FROM coordinators WHERE coord_key=? AND is_active=1", (key,))


async def get_staff_by_tg(tg_id):
    return await fetch_one("SELECT * FROM staff WHERE telegram_id=? AND is_active=1", (tg_id,))


async def get_ticket(ticket_id):
    return await fetch_one(
        """SELECT t.*, s.telegram_id AS staff_tg_id, s.full_name AS staff_name, s.position
           FROM tickets t JOIN staff s ON s.id=t.staff_id WHERE t.id=?""",
        (ticket_id,),
    )


async def add_ticket_message(ticket_id, sender, text):
    ts = now_str()
    await execute(
        "INSERT INTO ticket_messages(ticket_id, sender, text, created_at) VALUES (?,?,?,?)",
        (ticket_id, sender, text, ts),
    )
    await execute("UPDATE tickets SET updated_at=? WHERE id=?", (ts, ticket_id))


async def set_ticket_status(ticket_id, status):
    await execute("UPDATE tickets SET status=?, updated_at=? WHERE id=?", (status, now_str(), ticket_id))


async def is_coordinator(uid) -> bool:
    return bool(await get_coordinator_by_tg(uid))


def is_super(uid) -> bool:
    """Super adminlar faqat serverdagi ADMIN_IDS orqali belgilanadi."""
    return uid in ADMIN_TG_IDS


async def identity(uid):
    """Ariza uchun (ism, telefon). Ro'yxatdan o'tmagan bo'lsa None."""
    student = await accounts.student_by_tg(uid)
    if student:
        return student["full_name"], "+" + (student["phone"] or await accounts.get_phone(uid))
    worker = await get_coordinator_by_tg(uid) or await get_staff_by_tg(uid)
    if worker:
        phone = await accounts.get_phone(uid)
        return worker["full_name"], "+" + phone if phone else ""
    return None


async def notify_super(text):
    for uid in ADMIN_TG_IDS:
        try:
            await bot.send_message(uid, text, reply_markup=open_app_kb() if WEBAPP_URL else None)
        except TelegramAPIError:
            pass


async def register_student(user: types.User, student_id, full_name) -> str:
    before = await accounts.registration(user.id)
    status = await accounts.register(user.id, student_id, full_name)
    if status == "pending" and not (before and before["status"] == "pending"):
        r = await accounts.registration(user.id)
        await notify_super(f"🆕 Ro'yxatdan o'tish so'rovi\n👤 {r['full_name']}\n🎓 ID: {r['student_id']}\n📞 +{r['phone']}")
    return status


async def decide_registration(actor_id, reg_id, approve):
    r = await accounts.decide(reg_id, approve)
    await audit(actor_id, f"{'Tasdiqladi' if approve else 'Rad etdi'}: {r['full_name']}, ID {r['student_id']}")
    text = (
        "✅ Hisobingiz tasdiqlandi. Endi portaldan foydalanishingiz mumkin."
        if approve
        else "❌ So'rovingiz rad etildi. Ma'lumotlaringizni tekshirib, qaytadan yuboring."
    )
    try:
        await bot.send_message(r["telegram_id"], text, reply_markup=open_app_kb() if WEBAPP_URL else None)
    except TelegramAPIError:
        pass


async def link_account(table: str, code: str, user: types.User):
    """Shaxsiy kod egasini shu Telegram akkauntga bog'laydi. Kod noto'g'ri yoki band bo'lsa None."""
    row = await fetch_one(f"SELECT * FROM {table} WHERE invite_code=? AND is_active=1", (code.strip().upper(),))
    if not row or row["telegram_id"] not in (None, user.id):
        return None
    await upsert_user(user)
    await execute(f"UPDATE {table} SET telegram_id=? WHERE id=?", (user.id, row["id"]))
    if table == "coordinators":
        await execute("UPDATE coordinators SET last_login=? WHERE id=?", (now_str(), row["id"]))
        await set_role(user.id, "coordinator")
    else:
        await set_role(user.id, "teacher" if row["position"] == "teacher" else "staff")
    return row


async def renew_code(table: str, row_id) -> str:
    """Yangi kod beradi va eski akkauntni uzadi."""
    row = await fetch_one(f"SELECT * FROM {table} WHERE id=?", (row_id,))
    code = new_code()
    await execute(f"UPDATE {table} SET invite_code=?, telegram_id=NULL WHERE id=?", (code, row_id))
    if row["telegram_id"]:
        await set_role(row["telegram_id"], "student")
    return code


class Register(StatesGroup):
    student_id = State()
    full_name = State()


class StudentRegistration(StatesGroup):
    waiting_for_attachment = State()


class CoordinatorLogin(StatesGroup):
    waiting_for_code = State()


class StaffLogin(StatesGroup):
    waiting_for_code = State()


class BroadcastState(StatesGroup):
    waiting_for_content = State()
    waiting_for_button = State()
    waiting_for_target = State()
    waiting_for_when = State()
    waiting_for_datetime = State()
    waiting_for_repeat = State()
    waiting_for_confirm = State()


class TicketState(StatesGroup):
    waiting_for_text = State()


class StudentReply(StatesGroup):
    waiting_for_text = State()


class StaffReply(StatesGroup):
    waiting_for_text = State()


BTN_STUDENT = "🎓 Talaba sifatida kirish"
BTN_MY_APPS = "📄 Mening arizalarim"
BTN_COORDINATOR = "👔 Koordinator sifatida kirish"
BTN_CONTACT_STAFF = "💬 Xodimlar bilan muloqot"
BTN_STAFF_PANEL = "🧑‍🏫 Xodim sifatida kirish"
BTN_FAC_IT = "💻 Raqamli texnologiyalar fakulteti"
BTN_FAC_SOCIAL = "📚 Ijtimoiy fanlar fakulteti"
BTN_APPLICATIONS = "📋 Kelgan Arizalar Ro'yxati"
BTN_BROADCAST = "📢 Talabalarga E'lon / Tadbir Yuborish"
BTN_SCHEDULED = "🗓 Rejalashtirilgan xabarlar"
BTN_STATS = "📊 Statistika"
BTN_BUSY_TOGGLE = "🎓 Darsdaman rejimi"
BTN_EXPORT_CSV = "📥 CSV yuklab olish"
BTN_LOGOUT = "🚪 Chiqish (Logout)"
BTN_BACK = "⬅️ Bosh Menyuga Qaytish"
BTN_CANCEL = "❌ Bekor qilish"
BTN_SKIP_FILE = "⏭ Faylsiz yuborish"
BTN_OPEN_TICKETS = "🎫 Ochiq murojaatlar"


def reply_kb(*buttons, width=1):
    keys = [types.KeyboardButton(text=b) for b in buttons]
    rows = [keys[i:i + width] for i in range(0, len(keys), width)]
    return types.ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def menu_kb(*buttons, width=1):
    """Mini App yoqilganda menyu tugmalari kerak emas, eskilari ham olib tashlanadi."""
    return types.ReplyKeyboardRemove() if WEBAPP_URL else reply_kb(*buttons, width=width)


def open_app_kb():
    button = types.InlineKeyboardButton(text="📱 Ilovani ochish", web_app=types.WebAppInfo(url=WEBAPP_URL))
    return types.InlineKeyboardMarkup(inline_keyboard=[[button]])


def main_menu():
    return menu_kb(
        BTN_FAC_IT, BTN_FAC_SOCIAL, BTN_STUDENT, BTN_MY_APPS, BTN_CONTACT_STAFF, BTN_COORDINATOR, BTN_STAFF_PANEL
    )


def cancel_kb():
    return reply_kb(BTN_CANCEL)


def attachment_kb():
    return reply_kb(BTN_SKIP_FILE, BTN_CANCEL)


def coordinator_menu():
    return menu_kb(
        BTN_APPLICATIONS, BTN_BROADCAST, BTN_SCHEDULED, BTN_STATS,
        BTN_BUSY_TOGGLE, BTN_EXPORT_CSV, BTN_LOGOUT, BTN_BACK,
        width=2,
    )


def staff_menu():
    return menu_kb(BTN_OPEN_TICKETS, BTN_LOGOUT, BTN_BACK)


def inline(rows, width=1):
    keys = [types.InlineKeyboardButton(text=t, callback_data=d) for t, d in rows]
    return types.InlineKeyboardMarkup(inline_keyboard=[keys[i:i + width] for i in range(0, len(keys), width)])


def quick_reply_kb(app_id: int):
    return inline([(label, f"qrep:{app_id}:{key}") for key, label in QUICK_REPLIES.items()], 2)


def staff_ticket_kb(tid):
    return inline([("↩️ Javob berish", f"ans_{tid}"), ("✅ Yopish", f"cls_{tid}")], 2)


async def answer_long(message, text, reply_markup=None):
    """Telegram 4096 belgidan uzun xabarni qabul qilmaydi, shuning uchun bo'lib yuboriladi (oddiy matn)."""
    parts = [text[i:i + 4000] for i in range(0, len(text), 4000)]
    for i, part in enumerate(parts, 1):
        await message.answer(part, reply_markup=reply_markup if i == len(parts) else None)


async def send_content(chat_id, text, photo, btn_text=None, btn_url=None):
    markup = None
    if btn_text and btn_url:
        markup = types.InlineKeyboardMarkup(
            inline_keyboard=[[types.InlineKeyboardButton(text=btn_text, url=btn_url)]]
        )
    if photo:
        await bot.send_photo(chat_id, photo, caption=text or None, reply_markup=markup)
    else:
        await bot.send_message(chat_id, text, reply_markup=markup)


async def broadcast(text, photo, btn_text, btn_url, target):
    ok = fail = 0
    for uid in await audience(target):
        for _ in range(2):
            try:
                await send_content(uid, text, photo, btn_text, btn_url)
                ok += 1
                break
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
            except TelegramAPIError:
                fail += 1
                break
        else:
            fail += 1
        await asyncio.sleep(0.05)
    return ok, fail


FMT = "%Y-%m-%d %H:%M:%S"
STEP = {"daily": timedelta(days=1), "weekly": timedelta(weeks=1)}
scheduler = AsyncIOScheduler(timezone=TZ)


async def process_due():
    for m in await fetch_all(
        "SELECT * FROM scheduled_messages WHERE status='pending' AND send_at<=? ORDER BY send_at",
        (now_str(),),
    ):
        if m["repeat"] in STEP:
            nxt, now = datetime.strptime(m["send_at"], FMT), datetime.now(TZ).replace(tzinfo=None)
            while nxt <= now:
                nxt += STEP[m["repeat"]]
            await execute("UPDATE scheduled_messages SET send_at=? WHERE id=?", (nxt.strftime(FMT), m["id"]))
        else:
            await execute("UPDATE scheduled_messages SET status='done' WHERE id=?", (m["id"],))
        ok, _ = await broadcast(m["text"], m["photo_file_id"], m["button_text"], m["button_url"], m["target"])
        await execute("UPDATE scheduled_messages SET sent_count=sent_count+? WHERE id=?", (ok, m["id"]))


# --- ro'yxatdan o'tish --------------------------------------------
OPEN_TEXTS = {BTN_COORDINATOR, BTN_STAFF_PANEL, BTN_CANCEL, BTN_BACK}
OPEN_STATES = ("Register:", "CoordinatorLogin:", "StaffLogin:")


def phone_kb():
    return types.ReplyKeyboardMarkup(
        keyboard=[
            [types.KeyboardButton(text="📱 Telefon raqamni ulashish", request_contact=True)],
            [types.KeyboardButton(text=BTN_COORDINATOR)],
            [types.KeyboardButton(text=BTN_STAFF_PANEL)],
        ],
        resize_keyboard=True,
    )


async def ask_registration(message: types.Message, uid):
    if WEBAPP_URL:
        return await message.answer("Avval ilovada ro'yxatdan o'ting.", reply_markup=open_app_kb())
    r = await accounts.registration(uid)
    if r and r["status"] == "pending":
        return await message.answer("⏳ So'rovingiz ko'rib chiqilmoqda. Tasdiqlansa, xabar beramiz.")
    await message.answer(
        "Botdan foydalanish uchun bir marta ro'yxatdan o'ting. Telefon raqamingizni pastdagi tugma orqali ulashing.",
        reply_markup=phone_kb(),
    )


@dp.message.outer_middleware()
async def message_gate(handler, event: types.Message, data):
    """Ro'yxatdan o'tmaganlarga faqat kirish va ro'yxatdan o'tish ochiq."""
    if (
        event.contact
        or (event.text or "").startswith("/")
        or event.text in OPEN_TEXTS
        or (data.get("raw_state") or "").startswith(OPEN_STATES)
        or await identity(event.from_user.id)
    ):
        return await handler(event, data)
    await ask_registration(event, event.from_user.id)


@dp.callback_query.outer_middleware()
async def callback_gate(handler, event: types.CallbackQuery, data):
    if await identity(event.from_user.id):
        return await handler(event, data)
    await event.answer("Avval ro'yxatdan o'ting: /start", show_alert=True)


@dp.message(F.contact)
async def contact_shared(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    if message.contact.user_id != uid:
        return await message.answer("❗ Faqat o'zingizning raqamingizni tugma orqali ulashing.")
    await upsert_user(message.from_user)
    await accounts.save_phone(uid, message.contact.phone_number)
    if WEBAPP_URL or await identity(uid):
        return await message.answer("✅ Raqamingiz tasdiqlandi.", reply_markup=types.ReplyKeyboardRemove())
    await state.set_state(Register.student_id)
    await message.answer("🎓 Endi talaba ID raqamingizni kiriting:", reply_markup=cancel_kb())


@dp.message(CommandStart())
async def send_welcome(message: types.Message, state: FSMContext):
    await state.clear()
    await upsert_user(message.from_user)
    uid = message.from_user.id

    if WEBAPP_URL:
        await message.answer(
            "Assalomu alaykum! Axborot texnologiyalari va menejment universiteti portaliga xush kelibsiz.",
            reply_markup=types.ReplyKeyboardRemove(),
        )
        return await message.answer(
            "Barcha xizmatlar ilova ichida. Bu chatga faqat bildirishnomalar keladi.", reply_markup=open_app_kb()
        )

    coord = await get_coordinator_by_tg(uid)
    if coord:
        return await message.answer(
            f"Xush kelibsiz, {coord['full_name']}! Siz allaqachon ro'yxatdan o'tgansiz.",
            reply_markup=coordinator_menu(),
        )

    staff = await get_staff_by_tg(uid)
    if staff:
        return await message.answer(
            f"Xush kelibsiz, {staff['full_name']}! Siz allaqachon ro'yxatdan o'tgansiz.",
            reply_markup=staff_menu(),
        )

    if not await accounts.student_by_tg(uid):
        return await ask_registration(message, uid)

    await show_main_menu(
        message,
        "Assalomu alaykum! Axborot texnologiyalari va menejment universiteti "
        "Talabalar va Koordinatorlar Portali botiga xush kelibsiz.\n\n"
        "Tizimga kim sifatida kirmoqchisiz yoki fakultetni tanlang:",
    )


async def show_main_menu(message: types.Message, text="Bosh menyu:"):
    if WEBAPP_URL and text == "Bosh menyu:":
        text = "Davom etish uchun ilovani oching."
    await message.answer(text, reply_markup=main_menu())


@dp.message(Command("cancel"))
@dp.message(F.text == BTN_CANCEL)
async def cancel_any(message: types.Message, state: FSMContext):
    await state.clear()
    if not await identity(message.from_user.id):
        return await ask_registration(message, message.from_user.id)
    await show_main_menu(message, "Bekor qilindi.")


@dp.message(Register.student_id)
async def register_id(message: types.Message, state: FSMContext):
    if not accounts.clean_id(message.text):
        return await message.answer("❗ Talaba ID noto'g'ri. Guvohnomangizdagi raqamni kiriting.")
    await state.update_data(student_id=message.text)
    await state.set_state(Register.full_name)
    await message.answer("👤 Ism va familiyangizni kiriting:")


@dp.message(Register.full_name)
async def register_name(message: types.Message, state: FSMContext):
    try:
        status = await register_student(message.from_user, (await state.get_data())["student_id"], message.text)
    except accounts.AccountError as e:
        return await message.answer(f"❗ {e}")
    await state.clear()
    if status == "active":
        return await show_main_menu(message, "✅ Ro'yxatdan o'tdingiz!")
    await message.answer(
        "⏳ So'rovingiz super adminga yuborildi. Tasdiqlansa, xabar beramiz.", reply_markup=types.ReplyKeyboardRemove()
    )


@dp.message(F.text == BTN_BACK)
async def go_back(message: types.Message, state: FSMContext):
    await state.clear()
    if not await identity(message.from_user.id):
        return await ask_registration(message, message.from_user.id)
    await show_main_menu(message)


@dp.message(F.text == BTN_FAC_IT)
async def show_it_faculty(message: types.Message, state: FSMContext):
    await state.clear()
    staff_list = await fetch_all("SELECT * FROM staff WHERE faculty='it' AND is_active=1")
    if not staff_list:
        return await message.answer("Bu fakultet bo'yicha rahbarlar topilmadi.")
    text = "💻 <b>Raqamli texnologiyalar fakulteti rahbarlari va xodimlari:</b>\n\n"
    for s in staff_list:
        pos_name = POSITIONS.get(s["position"], s["position"])
        text += (
            f"👤 <b>{s['full_name']}</b>\n"
            f"📌 Lavozimi: {pos_name}\n"
            f"📞 Tel: {s['phone'] or 'Kiritilmagan'}\n"
            f"✉️ Email: {s['email'] or 'Kiritilmagan'}\n\n"
        )
    await message.answer(text, parse_mode="HTML")


@dp.message(F.text == BTN_FAC_SOCIAL)
async def show_social_faculty(message: types.Message, state: FSMContext):
    await state.clear()
    staff_list = await fetch_all("SELECT * FROM staff WHERE faculty='social' AND is_active=1")
    if not staff_list:
        return await message.answer("Bu fakultet bo'yicha rahbarlar topilmadi.")
    text = "📚 <b>Ijtimoiy fanlar fakulteti rahbarlari va xodimlari:</b>\n\n"
    for s in staff_list:
        pos_name = POSITIONS.get(s["position"], s["position"])
        text += (
            f"👤 <b>{s['full_name']}</b>\n"
            f"📌 Lavozimi: {pos_name}\n"
            f"📞 Tel: {s['phone'] or 'Kiritilmagan'}\n"
            f"✉️ Email: {s['email'] or 'Kiritilmagan'}\n\n"
        )
    await message.answer(text, parse_mode="HTML")


@dp.message(F.text == BTN_STUDENT)
async def student_entry(message: types.Message, state: FSMContext):
    await state.clear()
    rows = [(f"{c['full_name']} ({c['direction']})", f"coord_{c['coord_key']}") for c in await active_coordinators()]
    await message.answer(
        "O'zingiz bog'lanmoqchi bo'lgan yo'nalish yoki koordinatorni tanlang:",
        reply_markup=inline(rows),
    )


@dp.callback_query(F.data.startswith("coord_"))
async def select_coordinator(callback_query: types.CallbackQuery, state: FSMContext):
    coord_key = callback_query.data.split("_", 1)[1]
    info = await coordinator_by_key(coord_key)
    await callback_query.answer()
    if not info:
        return
    await state.update_data(coord_key=coord_key, direction=info["direction"], coord_name=info["full_name"])
    await state.set_state(StudentRegistration.waiting_for_attachment)
    await bot.send_message(
        callback_query.from_user.id,
        f"🎯 Tanlangan yo'nalish: {info['direction']}\n"
        f"👤 Mas'ul Koordinator: {info['full_name']}\n\n"
        "📎 Ariza matnini yozing yoki rasm/hujjat yuboring. Kerak bo'lmasa, «⏭ Faylsiz yuborish» tugmasini bosing.",
        reply_markup=attachment_kb(),
    )


async def create_application(user_id, name, phone, coord_key, note=None, file_id=None, file_type=None):
    """Arizani saqlaydi va koordinatorga xabar beradi. (ariza kodi, koordinator bandmi) qaytaradi."""
    direction = (await coordinator_by_key(coord_key))["direction"]
    app_id = await execute(
        """INSERT INTO applications(
               student_tg_id, student_name, phone, direction, coord_key,
               message_text, file_id, file_type, status, created_at
           ) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            user_id, name, phone, direction, coord_key,
            note or f"Yo'nalish: {direction}", file_id, file_type, "Kutilmoqda", now_str(),
        ),
    )
    app_code = f"#AR-{100 + app_id}"
    await execute("UPDATE applications SET app_code=? WHERE id=?", (app_code, app_id))

    caption = f"🆕 <b>Yangi ariza ({app_code})</b>\n👤 {esc(name)}\n📞 {esc(phone)}\n🎯 {esc(direction)}"
    if note:
        caption += f"\n📝 Izoh: {esc(note)}"
    coords = await fetch_all(
        "SELECT telegram_id, is_busy FROM coordinators WHERE coord_key=? AND telegram_id IS NOT NULL", (coord_key,)
    )
    for c in coords:
        try:
            # Rasm/hujjat izohi 1024 belgi bilan cheklangan, shuning uchun matn alohida yuboriladi
            await send_file(c["telegram_id"], file_id, file_type)
            await bot.send_message(
                c["telegram_id"], caption, parse_mode="HTML", reply_markup=quick_reply_kb(app_id)
            )
        except TelegramAPIError:
            logging.exception("Ariza %s koordinatorga yetkazilmadi", app_code)
    return app_code, any(c["is_busy"] for c in coords)


async def send_file(chat_id, file_id, file_type, caption=None):
    if file_type == "photo":
        await bot.send_photo(chat_id, file_id, caption=caption)
    elif file_type == "document":
        await bot.send_document(chat_id, file_id, caption=caption)


async def _finalize_application(
    message: types.Message,
    state: FSMContext,
    file_id: str = None,
    file_type: str = None,
    extra_note: str = None,
):
    d = await state.get_data()
    await state.clear()
    name, phone = await identity(message.from_user.id)
    if not await coordinator_by_key(d["coord_key"]):
        return await show_main_menu(message, "Bu koordinator endi faol emas. Boshqasini tanlang.")
    app_code, busy = await create_application(
        message.from_user.id, name, phone, d["coord_key"], extra_note, file_id, file_type
    )
    student_msg = (
        f"🎉 Arizangiz muvaffaqiyatli qabul qilindi!\n\n"
        f"🆔 Ariza kodi: <b>{app_code}</b>\n"
        f"📌 Holat: <b>Kutilmoqda</b>\n"
        f"👤 Talaba: {esc(name)}\n"
        f"📞 Tel: {phone}\n"
        f"🎯 Yo'nalish: {d['direction']}\n"
        f"👔 Koordinator: {d['coord_name']}"
    )
    if busy:
        student_msg += "\n\n⏳ <i>Koordinator hozir darsda — javob biroz kechikishi mumkin.</i>"

    await message.answer(student_msg, parse_mode="HTML")
    await show_main_menu(message)


@dp.message(StudentRegistration.waiting_for_attachment)
async def get_attachment(message: types.Message, state: FSMContext):
    if len(message.text or message.caption or "") > 3000:
        return await message.answer("❗ Izoh 3000 belgidan oshmasligi kerak.")
    if message.text == BTN_SKIP_FILE:
        return await _finalize_application(message, state)
    if message.photo:
        return await _finalize_application(
            message,
            state,
            file_id=message.photo[-1].file_id,
            file_type="photo",
            extra_note=(message.caption or "").strip() or None,
        )
    if message.document:
        return await _finalize_application(
            message,
            state,
            file_id=message.document.file_id,
            file_type="document",
            extra_note=(message.caption or "").strip() or None,
        )
    if message.text and message.text.strip():
        return await _finalize_application(message, state, extra_note=message.text.strip())
    await message.answer("Iltimos, rasm/hujjat yuboring yoki «⏭ Faylsiz yuborish» tugmasini bosing.")


@dp.message(F.text == BTN_MY_APPS)
async def my_applications(message: types.Message, state: FSMContext):
    await state.clear()
    rows = await fetch_all(
        """SELECT app_code, id, direction, status, reply_text, created_at
           FROM applications
           WHERE student_tg_id=?
           ORDER BY id DESC LIMIT 15""",
        (message.from_user.id,),
    )
    if not rows:
        return await message.answer("📄 Sizda hali yuborilgan arizalar mavjud emas.")

    lines = ["📄 <b>Sizning arizalaringiz:</b>\n"]
    for r in rows:
        code = r["app_code"] or f"#AR-{100 + r['id']}"
        status = r["status"] or "Kutilmoqda"
        line = f"• <b>{code}</b> — {r['direction']}\n  📌 Holat: <b>{status}</b> ({r['created_at'][:16]})"
        if r["reply_text"]:
            line += f"\n  💬 Javob: <i>{r['reply_text']}</i>"
        lines.append(line)

    await message.answer("\n\n".join(lines), parse_mode="HTML")


async def own_application(uid, app_id):
    """Koordinator ko'ra oladigan ariza, aks holda None."""
    app_row = await fetch_one("SELECT * FROM applications WHERE id=?", (app_id,))
    coord = await get_coordinator_by_tg(uid)
    if app_row and coord and (coord["is_admin"] or coord["coord_key"] == app_row["coord_key"]):
        return app_row
    return None


async def reply_application(uid, app_id, key) -> bool:
    app_row = await own_application(uid, app_id)
    if not app_row or key not in QUICK_REPLIES:
        return False
    app_code = app_row["app_code"] or f"#AR-{100 + app_row['id']}"
    new_status = "Hal qilindi" if key == "solved" else "Ko‘rib chiqilmoqda"
    await execute(
        "UPDATE applications SET status=?, reply_text=? WHERE id=?", (new_status, QUICK_REPLIES[key], app_row["id"])
    )
    try:
        await bot.send_message(
            app_row["student_tg_id"],
            f"🔔 <b>{app_code}</b> arizangiz bo‘yicha yangilanish:\n"
            f"📌 Holat: <b>{new_status}</b>\n"
            f"💬 Javob: <b>{QUICK_REPLIES[key]}</b>",
            parse_mode="HTML",
        )
    except TelegramAPIError:
        pass
    return True


@dp.callback_query(F.data.startswith("qrep:"))
async def handle_quick_reply(call: types.CallbackQuery):
    _, app_id, key = call.data.split(":", 2)
    if not await reply_application(call.from_user.id, app_id, key):
        return await call.answer("⛔ Ruxsat yo'q", show_alert=True)
    await call.answer("Javob yuborildi!")
    if isinstance(call.message, types.Message):
        try:
            await call.message.edit_reply_markup(reply_markup=None)
        except TelegramAPIError:
            pass


@dp.message(F.text == BTN_COORDINATOR)
async def coordinator_entry(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    coord = await get_coordinator_by_tg(uid)
    if coord:
        return await message.answer(f"Xush kelibsiz, {coord['full_name']}!", reply_markup=coordinator_menu())
    await state.set_state(CoordinatorLogin.waiting_for_code)
    await message.answer(
        "👔 Koordinator sifatida kirish uchun administrator bergan shaxsiy kodni kiriting:",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )


BAD_CODE = "❌ Kod noto'g'ri yoki boshqa akkauntga bog'langan. Qaytadan kiriting yoki administratorga murojaat qiling:"


@dp.message(CoordinatorLogin.waiting_for_code)
async def coordinator_code_entered(message: types.Message, state: FSMContext):
    coord = await link_account("coordinators", message.text or "", message.from_user)
    if not coord:
        return await message.answer(BAD_CODE)
    await state.clear()
    await message.answer(f"🎉 Xush kelibsiz, {coord['full_name']}!", reply_markup=coordinator_menu())


@dp.message(Command("codes"))
async def list_codes(message: types.Message):
    if message.chat.type != "private" or not is_super(message.from_user.id):
        return await message.answer("⛔ Ruxsat yo'q")
    rows = await fetch_all(
        """SELECT login, full_name, direction AS title, invite_code, telegram_id FROM coordinators
           UNION ALL
           SELECT login, full_name, position AS title, invite_code, telegram_id FROM staff"""
    )
    lines = [
        f"{'✅' if x['telegram_id'] else '▫️'} {x['full_name']} ({POSITIONS.get(x['title'], x['title'])})\n"
        f"{x['login']}: {x['invite_code']}"
        for x in rows
    ]
    await message.answer("🔑 Shaxsiy kodlar (✅ — bog'langan). Kodni almashtirish: /newcode login")
    for i in range(0, len(lines), 20):
        await message.answer("\n\n".join(lines[i:i + 20]))


@dp.message(Command("newcode"))
async def reset_code(message: types.Message, command: CommandObject):
    if message.chat.type != "private" or not is_super(message.from_user.id):
        return await message.answer("⛔ Ruxsat yo'q")
    login = (command.args or "").strip().lower()
    for table in ("coordinators", "staff"):
        row = await fetch_one(f"SELECT * FROM {table} WHERE login=?", (login,))
        if row:
            code = await renew_code(table, row["id"])
            await audit(message.from_user.id, f"Yangi kod: {row['full_name']}")
            return await message.answer(f"🔑 {row['full_name']} uchun yangi kod: {code}\nEski akkaunt uzildi.")
    await message.answer("Login topilmadi. Namuna: /newcode kamronbek123")


async def unlink_account(uid):
    await execute("UPDATE coordinators SET telegram_id=NULL WHERE telegram_id=?", (uid,))
    await execute("UPDATE staff SET telegram_id=NULL WHERE telegram_id=?", (uid,))
    await set_role(uid, "student")


@dp.message(F.text == BTN_LOGOUT)
async def logout(message: types.Message, state: FSMContext):
    await state.clear()
    await unlink_account(message.from_user.id)
    await show_main_menu(message, "Tizimdan chiqdingiz.")


@dp.message(F.text == BTN_APPLICATIONS)
async def show_applications(message: types.Message, state: FSMContext):
    await state.clear()
    coord = await get_coordinator_by_tg(message.from_user.id)
    if not coord:
        return await message.answer("⛔ Avval koordinator sifatida tizimga kiring.")
    apps = await applications_for(coord)
    if not apps:
        return await message.answer("📋 Hozircha hech qanday ariza kelmadi.")
    chunk = f"📋 Jami kelgan arizalar: {len(apps)} ta\n\n"
    for i, a in enumerate(apps, 1):
        code = a["app_code"] or f"#AR-{100 + a['id']}"
        status = a["status"] or "Kutilmoqda"
        item = (
            f"{i}. <b>{code}</b> — {esc(a['student_name'])}\n"
            f"   📞 Tel: {a['phone']}\n"
            f"   🎯 Yo'nalish: {a['direction']}\n"
            f"   📌 Holat: {status}\n"
            f"   🕒 {a['created_at'][:16]}\n\n"
        )
        if len(chunk) + len(item) > 4000:
            await message.answer(chunk, parse_mode="HTML")
            chunk = ""
        chunk += item
    if chunk:
        await message.answer(chunk, parse_mode="HTML")


@dp.message(F.text == BTN_STATS)
async def show_stats(message: types.Message, state: FSMContext):
    await state.clear()
    if not await is_coordinator(message.from_user.id):
        return await message.answer("⛔ Avval koordinator sifatida tizimga kiring.")

    today_prefix = datetime.now(TZ).strftime("%Y-%m-%d")
    today_row = await fetch_one(
        "SELECT COUNT(*) AS cnt FROM applications WHERE created_at LIKE ?",
        (f"{today_prefix}%",),
    )
    active_users_row = await fetch_one("SELECT COUNT(*) AS cnt FROM students WHERE telegram_id IS NOT NULL")
    top_dirs = await fetch_all(
        """SELECT direction, COUNT(*) AS cnt
           FROM applications
           GROUP BY direction
           ORDER BY cnt DESC LIMIT 5"""
    )

    top_text = "Ma'lumot yetarli emas"
    if top_dirs:
        top_text = "\n".join(f"  • {d['direction']}: <b>{d['cnt']}</b> ta" for d in top_dirs)

    await message.answer(
        f"📊 <b>Statistika ({today_prefix})</b>\n\n"
        f"📥 Bugungi arizalar: <b>{today_row['cnt']}</b> ta\n"
        f"🎓 Faol talabalar: <b>{active_users_row['cnt']}</b> nafar\n\n"
        f"🔥 <b>Ko‘p murojaat tushgan yo‘nalishlar:</b>\n{top_text}",
        parse_mode="HTML",
    )


@dp.message(F.text == BTN_BUSY_TOGGLE)
async def toggle_busy_mode(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    row = await fetch_one("SELECT is_busy, full_name FROM coordinators WHERE telegram_id=?", (uid,))
    if not row:
        return await message.answer("⛔ Bu tugma faqat bazadagi koordinatorlar uchun.")
    new_val = 0 if row["is_busy"] else 1
    await execute("UPDATE coordinators SET is_busy=? WHERE telegram_id=?", (new_val, uid))
    if new_val:
        await message.answer(
            "🎓 <b>Darsdaman rejimi YOQILDI.</b> Yangi ariza yuborgan talabalarga javob kechikishi mumkinligi xabar qilinadi.",
            parse_mode="HTML",
        )
    else:
        await message.answer("✅ <b>Darsdaman rejimi O‘CHIRILDI.</b>", parse_mode="HTML")


def applications_csv(apps) -> types.BufferedInputFile:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Kod", "Talaba", "Talaba ID", "Guruh", "Telefon", "Yo'nalish", "Holat", "Javob", "Sana"])
    for a in apps:
        # "=" kabi belgilar bilan boshlangan ism Excelda formula bo'lib ishlamasligi uchun
        name = "'" + a["student_name"] if a["student_name"][:1] in "=+-@" else a["student_name"]
        writer.writerow([
            a["app_code"] or f"#AR-{100 + a['id']}",
            name,
            a["student_id"] or "",
            a["group_name"] or "",
            a["phone"],
            a["direction"],
            a["status"] or "Kutilmoqda",
            a["reply_text"] or "",
            a["created_at"],
        ])
    return types.BufferedInputFile(
        buf.getvalue().encode("utf-8-sig"),
        filename=f"arizalar_{datetime.now(TZ).strftime('%Y%m%d_%H%M')}.csv",
    )


@dp.message(F.text == BTN_EXPORT_CSV)
async def export_csv(message: types.Message, state: FSMContext):
    await state.clear()
    coord = await get_coordinator_by_tg(message.from_user.id)
    if not coord:
        return await message.answer("⛔ Avval koordinator sifatida tizimga kiring.")
    apps = await applications_for(coord)
    if not apps:
        return await message.answer("Eksport qilish uchun arizalar yo‘q.")
    await message.answer_document(applications_csv(apps), caption="📥 Arizalar ro‘yxati (CSV)")


@dp.message(F.text == BTN_BROADCAST)
async def start_broadcast(message: types.Message, state: FSMContext):
    await state.clear()
    if not await is_coordinator(message.from_user.id):
        return await message.answer("⛔ Avval koordinator sifatida tizimga kiring.")
    await state.set_state(BroadcastState.waiting_for_content)
    await message.answer(
        "📝 E'lon matnini yozing yoki rasm yuboring (matn rasmga izoh bo'lib ketadi).",
        reply_markup=cancel_kb(),
    )


@dp.message(BroadcastState.waiting_for_content, F.text | F.photo)
async def bc_content(message: types.Message, state: FSMContext):
    photo = message.photo[-1].file_id if message.photo else None
    text = message.caption if photo else message.text
    if photo and text and len(text) > 1024:
        return await message.answer("❗ Rasm izohi 1024 belgidan oshmasligi kerak.")
    await state.update_data(text=text, photo=photo)
    await state.set_state(BroadcastState.waiting_for_button)
    await message.answer("🔘 Inline tugma qo'shasizmi?\nFormat: Tugma matni | https://havola.uz\nKerak bo'lmasa: yo'q")


@dp.message(BroadcastState.waiting_for_button)
async def bc_button(message: types.Message, state: FSMContext):
    raw = (message.text or "").strip()
    btn_text = btn_url = None
    if raw.lower() not in {"yo'q", "yoq", "yo‘q", "-", "no"}:
        if "|" not in raw:
            return await message.answer("❗ Format: Tugma matni | https://havola.uz  (yoki: yo'q)")
        btn_text, btn_url = (p.strip() for p in raw.split("|", 1))
        if not btn_text or not btn_url.startswith(("http://", "https://", "tg://")):
            return await message.answer("❗ Havola http:// yoki https:// bilan boshlanishi kerak.")
    await state.update_data(btn_text=btn_text, btn_url=btn_url)
    await state.set_state(BroadcastState.waiting_for_target)
    await message.answer(
        "👥 Kimga yuboriladi?",
        reply_markup=inline([
            ("👥 Hamma foydalanuvchilar", "target_all"),
            ("🎓 Faqat talabalar", "target_students"),
            ("👨‍🏫 Faqat o'qituvchilar", "target_teachers"),
            ("🏛 Faqat xodimlar", "target_staff"),
            ("👔 Faqat koordinatorlar", "target_coordinators"),
        ]),
    )


@dp.callback_query(BroadcastState.waiting_for_target, F.data.startswith("target_"))
async def bc_target(call: types.CallbackQuery, state: FSMContext):
    await call.answer()
    await state.update_data(target=call.data.split("_", 1)[1])
    await state.set_state(BroadcastState.waiting_for_when)
    await call.message.edit_text(
        "⏰ Qachon yuboriladi?",
        reply_markup=inline([("⚡ Hozir yuborish", "when_now"), ("🗓 Rejalashtirish", "when_later")]),
    )


@dp.callback_query(BroadcastState.waiting_for_when, F.data.startswith("when_"))
async def bc_when(call: types.CallbackQuery, state: FSMContext):
    await call.answer()
    if call.data == "when_now":
        await state.update_data(when="now", send_at=None, repeat="once")
        await call.message.delete()
        return await bc_show_confirm(call.from_user.id, state)
    await state.update_data(when="later")
    await state.set_state(BroadcastState.waiting_for_datetime)
    await call.message.edit_text("🗓 Sana va vaqtni kiriting (Toshkent vaqti):\nFormat: 2026-12-01 09:30")


@dp.message(BroadcastState.waiting_for_datetime)
async def bc_datetime(message: types.Message, state: FSMContext):
    try:
        dt = datetime.strptime((message.text or "").strip(), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    except ValueError:
        return await message.answer("❗ Format noto'g'ri. Masalan: 2026-12-01 09:30")
    if dt <= datetime.now(TZ):
        return await message.answer("❗ Vaqt kelajakda bo'lishi kerak.")
    await state.update_data(send_at=dt.strftime(FMT))
    await state.set_state(BroadcastState.waiting_for_repeat)
    await message.answer(
        "🔁 Takrorlansinmi?",
        reply_markup=inline([("1️⃣ Bir marta", "rep_once"), ("📆 Har kuni", "rep_daily"), ("🔁 Har hafta", "rep_weekly")]),
    )


@dp.callback_query(BroadcastState.waiting_for_repeat, F.data.startswith("rep_"))
async def bc_repeat(call: types.CallbackQuery, state: FSMContext):
    await call.answer()
    await state.update_data(repeat=call.data.split("_", 1)[1])
    await call.message.delete()
    await bc_show_confirm(call.from_user.id, state)


async def bc_show_confirm(chat_id, state: FSMContext):
    d = await state.get_data()
    await state.set_state(BroadcastState.waiting_for_confirm)
    await bot.send_message(chat_id, "👁 Xabar ko'rinishi:")
    try:
        await send_content(chat_id, d["text"], d["photo"], d["btn_text"], d["btn_url"])
    except TelegramAPIError as e:
        await state.clear()
        return await bot.send_message(
            chat_id, f"❗ Telegram bu xabarni qabul qilmadi: {e.message}", reply_markup=coordinator_menu()
        )
    when = "hozir" if d["when"] == "now" else f"{d['send_at'][:16]} ({REPEAT_NAMES[d['repeat']]})"
    await bot.send_message(
        chat_id,
        f"👥 Auditoriya: {TARGET_NAMES[d['target']]}\n⏰ Yuborish: {when}\n\nTasdiqlaysizmi?",
        reply_markup=inline([("✅ Tasdiqlash", "confirm_yes"), ("❌ Bekor", "confirm_no")], 2),
    )


background_tasks = set()


async def _send_now(chat_id, d):
    ok, fail = await broadcast(d["text"], d["photo"], d["btn_text"], d["btn_url"], d["target"])
    await bot.send_message(
        chat_id,
        f"✅ E'loningiz {ok} ta foydalanuvchiga yetkazildi!\n⚠️ Yetib bormadi: {fail} ta",
        reply_markup=coordinator_menu(),
    )


def start_broadcast_task(chat_id, d):
    task = asyncio.create_task(_send_now(chat_id, d))
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)


async def schedule_broadcast(uid, d) -> int:
    return await execute(
        """INSERT INTO scheduled_messages(created_by, text, photo_file_id, button_text, button_url, target, send_at, repeat)
           VALUES (?,?,?,?,?,?,?,?)""",
        (uid, d["text"], d["photo"], d["btn_text"], d["btn_url"], d["target"], d["send_at"], d["repeat"]),
    )


@dp.callback_query(BroadcastState.waiting_for_confirm, F.data.startswith("confirm_"))
async def bc_confirm(call: types.CallbackQuery, state: FSMContext):
    await call.answer()
    d = await state.get_data()
    await state.clear()
    await call.message.edit_reply_markup()
    if call.data == "confirm_no":
        return await call.message.answer("Bekor qilindi.", reply_markup=coordinator_menu())
    if d["when"] == "now":
        await call.message.answer("⏳ Yuborilmoqda...")
        start_broadcast_task(call.from_user.id, d)
    else:
        sid = await schedule_broadcast(call.from_user.id, d)
        await call.message.answer(f"🗓 Rejalashtirildi (#{sid}): {d['send_at'][:16]}", reply_markup=coordinator_menu())


@dp.message(F.text == BTN_SCHEDULED)
async def list_scheduled(message: types.Message, state: FSMContext):
    await state.clear()
    if not await is_coordinator(message.from_user.id):
        return await message.answer("⛔ Avval koordinator sifatida tizimga kiring.")
    rows = await fetch_all("SELECT * FROM scheduled_messages WHERE status='pending' ORDER BY send_at LIMIT 10")
    if not rows:
        return await message.answer("Rejalashtirilgan xabarlar yo'q.")
    for r in rows:
        await message.answer(
            f"#{r['id']} • {r['send_at'][:16]} • {REPEAT_NAMES[r['repeat']]} • {TARGET_NAMES[r['target']]}\n"
            f"{(r['text'] or '[rasm]')[:80]}",
            reply_markup=inline([("🗑 Bekor qilish", f"sched_cancel_{r['id']}")]),
        )


@dp.callback_query(F.data.startswith("sched_cancel_"))
async def cancel_scheduled(call: types.CallbackQuery):
    if not await is_coordinator(call.from_user.id):
        return await call.answer("⛔ Ruxsat yo'q", show_alert=True)
    await execute(
        "UPDATE scheduled_messages SET status='cancelled' WHERE id=? AND status='pending'",
        (int(call.data.rsplit("_", 1)[1]),),
    )
    await call.answer("Bekor qilindi")
    await call.message.edit_text("🗑 Bekor qilingan.")


TICKET_RE = re.compile(r"#T(\d+)")


@dp.message(F.text == BTN_CONTACT_STAFF)
async def contact_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Kim bilan bog'lanmoqchisiz?",
        reply_markup=inline([(t, f"pos_{k}") for k, t in POSITIONS.items()]),
    )


@dp.callback_query(F.data.startswith("pos_"))
async def choose_position(call: types.CallbackQuery):
    await call.answer()
    position = call.data[4:]
    staff = await fetch_all("SELECT * FROM staff WHERE position=? AND is_active=1", (position,))
    if not staff:
        return await call.message.answer("Hozircha bu bo'limda xodim yo'q.")
    await call.message.edit_text(
        f"{POSITIONS[position]} — xodimni tanlang:",
        reply_markup=inline([(s["full_name"], f"stf_{s['id']}") for s in staff]),
    )


@dp.callback_query(F.data.startswith("stf_"))
async def choose_staff(call: types.CallbackQuery, state: FSMContext):
    await call.answer()
    staff = await fetch_one("SELECT * FROM staff WHERE id=?", (int(call.data[4:]),))
    if not staff:
        return await call.message.answer("Bu xodim topilmadi.")
    await state.update_data(staff_id=staff["id"])
    await state.set_state(TicketState.waiting_for_text)
    await call.message.answer(f"✍️ {staff['full_name']}ga murojaatingizni yozing:", reply_markup=cancel_kb())


async def create_ticket(student_id, staff_id) -> int:
    ts = now_str()
    return await execute(
        "INSERT INTO tickets(student_tg_id, staff_id, created_at, updated_at) VALUES (?,?,?,?)",
        (student_id, staff_id, ts, ts),
    )


async def post_student_message(u: types.User, ticket, text):
    ticket_id = ticket["id"]
    await add_ticket_message(ticket_id, "student", text)
    await set_ticket_status(ticket_id, "open")
    if ticket["staff_tg_id"]:
        try:
            await bot.send_message(
                ticket["staff_tg_id"],
                f"🎫 #T{ticket_id}\n👤 {u.full_name}{f' (@{u.username})' if u.username else ''}\n\n{text}\n\n"
                "↩️ Javob berish uchun shu xabarga Reply qiling yoki tugmani bosing.",
                reply_markup=staff_ticket_kb(ticket_id),
            )
        except TelegramAPIError:
            pass


async def post_staff_answer(t, text) -> bool:
    """Javobni saqlaydi; talabaga yetkazilgan bo'lsa True."""
    await add_ticket_message(t["id"], "staff", text)
    await set_ticket_status(t["id"], "answered")
    try:
        await bot.send_message(
            t["student_tg_id"],
            f"📩 {POSITIONS[t['position']]} {t['staff_name']} javobi (#T{t['id']}):\n\n{text}",
            reply_markup=inline([("✍️ Javob yozish", f"cont_{t['id']}")]),
        )
        return True
    except TelegramAPIError:
        return False


async def finish_ticket(t):
    await set_ticket_status(t["id"], "closed")
    try:
        await bot.send_message(t["student_tg_id"], f"✅ Murojaatingiz #T{t['id']} yopildi.")
    except TelegramAPIError:
        pass


async def deliver_student_message(message: types.Message, state: FSMContext, ticket_id: int):
    text = message.text or ""
    if not text.strip():
        return await message.answer("❗ Iltimos, matn yuboring.")
    if len(text) > 3500:
        return await message.answer("❗ Xabar 3500 belgidan oshmasligi kerak.")
    ticket = await get_ticket(ticket_id)
    if ticket["status"] == "closed":
        await state.clear()
        return await message.answer("Bu murojaat yopilgan.", reply_markup=main_menu())
    await state.clear()
    await post_student_message(message.from_user, ticket, text)
    await message.answer(f"✅ Murojaatingiz yuborildi (#T{ticket_id}). Javobni shu yerda olasiz.")
    await show_main_menu(message)


@dp.message(TicketState.waiting_for_text)
async def new_ticket(message: types.Message, state: FSMContext):
    if not (message.text or "").strip() or len(message.text) > 3500:
        return await message.answer("❗ Iltimos, 3500 belgigacha matn yuboring.")
    staff_id = (await state.get_data())["staff_id"]
    ticket_id = await create_ticket(message.from_user.id, staff_id)
    await deliver_student_message(message, state, ticket_id)


@dp.callback_query(F.data.startswith("cont_"))
async def student_continue(call: types.CallbackQuery, state: FSMContext):
    ticket = await get_ticket(int(call.data[5:]))
    if not ticket or ticket["student_tg_id"] != call.from_user.id:
        return await call.answer("⛔ Ruxsat yo'q", show_alert=True)
    if ticket["status"] == "closed":
        return await call.answer("Bu murojaat yopilgan.", show_alert=True)
    await call.answer()
    await state.update_data(ticket_id=ticket["id"])
    await state.set_state(StudentReply.waiting_for_text)
    await call.message.answer("✍️ Javobingizni yozing:", reply_markup=cancel_kb())


@dp.message(StudentReply.waiting_for_text)
async def student_reply(message: types.Message, state: FSMContext):
    await deliver_student_message(message, state, (await state.get_data())["ticket_id"])


@dp.message(F.text == BTN_STAFF_PANEL)
async def staff_panel(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    staff = await get_staff_by_tg(uid)
    if staff:
        return await message.answer(f"Xush kelibsiz, {staff['full_name']}!", reply_markup=staff_menu())
    await state.set_state(StaffLogin.waiting_for_code)
    await message.answer(
        "🧑‍🏫 Rahbariyat / Xodim sifatida kirish uchun administrator bergan shaxsiy kodni kiriting:",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )


@dp.message(StaffLogin.waiting_for_code)
async def staff_code_entered(message: types.Message, state: FSMContext):
    staff = await link_account("staff", message.text or "", message.from_user)
    if not staff:
        return await message.answer(BAD_CODE)
    await state.clear()
    await message.answer(f"🎉 Xush kelibsiz, {staff['full_name']}!", reply_markup=staff_menu())


@dp.message(F.text == BTN_OPEN_TICKETS)
async def open_tickets(message: types.Message, state: FSMContext):
    await state.clear()
    staff = await get_staff_by_tg(message.from_user.id)
    if not staff:
        return await message.answer("⛔ Siz xodim sifatida tasdiqlanmagansiz.")
    tickets = await fetch_all(
        "SELECT * FROM tickets WHERE staff_id=? AND status!='closed' ORDER BY updated_at DESC LIMIT 20",
        (staff["id"],),
    )
    if not tickets:
        return await message.answer("Ochiq murojaatlar yo'q 🎉")
    await message.answer(
        "Ochiq murojaatlar:",
        reply_markup=inline([(f"#T{t['id']} • {t['status']} • {t['updated_at'][:16]}", f"view_{t['id']}") for t in tickets]),
    )


async def own_ticket(user_id, ticket_id):
    t = await get_ticket(ticket_id)
    return t if t and t["staff_tg_id"] == user_id else None


@dp.callback_query(F.data.startswith("view_"))
async def view_ticket(call: types.CallbackQuery):
    t = await own_ticket(call.from_user.id, int(call.data[5:]))
    if not t:
        return await call.answer("⛔ Ruxsat yo'q", show_alert=True)
    await call.answer()
    hist = await fetch_all("SELECT * FROM ticket_messages WHERE ticket_id=? ORDER BY id DESC LIMIT 10", (t["id"],))
    lines = [f"{'👤' if m['sender'] == 'student' else '🧑‍🏫'} {m['text']}" for m in reversed(hist)]
    await answer_long(
        call.message,
        f"🎫 #T{t['id']} ({t['status']})\n\n" + "\n\n".join(lines),
        reply_markup=staff_ticket_kb(t["id"]),
    )


@dp.callback_query(F.data.startswith("ans_"))
async def staff_answer_button(call: types.CallbackQuery, state: FSMContext):
    t = await own_ticket(call.from_user.id, int(call.data[4:]))
    if not t:
        return await call.answer("⛔ Ruxsat yo'q", show_alert=True)
    await call.answer()
    await state.update_data(ticket_id=t["id"])
    await state.set_state(StaffReply.waiting_for_text)
    await call.message.answer(f"✍️ #T{t['id']} uchun javobingizni yozing:", reply_markup=cancel_kb())


async def send_staff_answer(message: types.Message, state: FSMContext, ticket_id: int):
    t = await own_ticket(message.from_user.id, ticket_id)
    if not t:
        return await message.answer("⛔ Bu murojaat sizga tegishli emas.")
    if t["status"] == "closed":
        return await message.answer("Bu murojaat yopilgan.")
    if len(message.text) > 3500:
        return await message.answer("❗ Xabar 3500 belgidan oshmasligi kerak.")
    await state.clear()
    delivered = await post_staff_answer(t, message.text)
    await message.answer(
        "✅ Javob talabaga yuborildi." if delivered else "⚠️ Talabaga yetkazib bo'lmadi.", reply_markup=staff_menu()
    )


@dp.message(StaffReply.waiting_for_text, F.text)
async def staff_answer_text(message: types.Message, state: FSMContext):
    await send_staff_answer(message, state, (await state.get_data())["ticket_id"])


def _is_ticket_reply(m: types.Message) -> bool:
    return bool(m.reply_to_message and m.reply_to_message.text and TICKET_RE.search(m.reply_to_message.text))


@dp.message(F.text, _is_ticket_reply)
async def native_reply(message: types.Message, state: FSMContext):
    ticket_id = int(TICKET_RE.search(message.reply_to_message.text).group(1))
    ticket = await get_ticket(ticket_id)
    if ticket and ticket["student_tg_id"] == message.from_user.id and ticket["staff_tg_id"] != message.from_user.id:
        return await deliver_student_message(message, state, ticket_id)
    await send_staff_answer(message, state, ticket_id)


@dp.callback_query(F.data.startswith("cls_"))
async def close_ticket(call: types.CallbackQuery):
    t = await own_ticket(call.from_user.id, int(call.data[4:]))
    if not t:
        return await call.answer("⛔ Ruxsat yo'q", show_alert=True)
    await finish_ticket(t)
    await call.answer("Yopildi")


async def main():
    await init_db()
    await seed_coordinators()
    await seed_staff()
    scheduler.add_job(process_due, "interval", minutes=1, max_instances=1, coalesce=True, id="process_due")
    scheduler.start()
    runner = None
    try:
        if WEBAPP_URL:
            runner = await webapp.start(sys.modules[__name__], WEB_HOST, WEB_PORT)
            await bot.set_chat_menu_button(
                menu_button=types.MenuButtonWebApp(text="Ochish", web_app=types.WebAppInfo(url=WEBAPP_URL))
            )
        else:
            await bot.set_chat_menu_button(menu_button=types.MenuButtonDefault())
        await bot.delete_webhook()
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown(wait=False)
        if runner:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
