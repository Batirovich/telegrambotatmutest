"""Sozlamalar: hammasi .env faylidan yoki muhit o'zgaruvchilaridan olinadi."""
import os
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()


def number(name, default):
    try:
        return int(os.getenv(name) or default)
    except ValueError:
        raise SystemExit(f"{name} son bo'lishi kerak.")


TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
SUPER_ADMINS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.isdigit()}
WEB_HOST = os.getenv("WEB_HOST", "127.0.0.1")
WEB_PORT = number("PORT", 8080)
DB_PATH = os.getenv("DB_PATH", "bot.db")
BACKUP_DIR = os.getenv("BACKUP_DIR", "backups")
BACKUP_KEEP = number("BACKUP_KEEP", 14)
CODE_DAYS = number("CODE_DAYS", 7)
REMIND_HOURS = number("REMIND_HOURS", 48)
RETENTION_DAYS = number("RETENTION_DAYS", 0)
TZ = ZoneInfo("Asia/Tashkent")
FMT = "%Y-%m-%d %H:%M:%S"

FACULTIES = {"it": "Raqamli texnologiyalar fakulteti", "social": "Ijtimoiy fanlar fakulteti"}
STAFF_ROLES = {
    "teacher": "O'qituvchi",
    "tutor": "Tyutor / Yetakchi",
    "curator": "Kurator / Registrator",
    "dean": "Dekan",
    "vice_dean": "Prorektor / Zam dekan",
}
ROLES = {**STAFF_ROLES, "coordinator": "Koordinator", "admin": "Admin"}

if not TOKEN:
    raise SystemExit("BOT_TOKEN topilmadi. .env.example faylidan .env yarating va tokenni kiriting.")
if not WEBAPP_URL.startswith("https://"):
    raise SystemExit("WEBAPP_URL topilmadi yoki https:// bilan boshlanmagan. README.md dagi ngrok bo'limiga qarang.")


def faculty_code(value) -> str:
    """'IT', 'Raqamli texnologiyalar' kabi yozuvlarni fakultet kodiga aylantiradi."""
    text = str(value or "").strip().lower()
    if text == "it" or "raqamli" in text:
        return "it"
    if text == "social" or "ijtimoiy" in text:
        return "social"
    return ""
