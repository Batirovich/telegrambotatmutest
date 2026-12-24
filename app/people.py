"""Xodimlar, rollar, shaxsiy kodlar va ruxsatlar."""
import hashlib
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import config, db, students
from .students import UserError

COLUMNS = {
    "full_name": {"full_name", "name", "fio", "ism"},
    "role": {"role", "rol", "lavozim"},
    "direction": {"direction", "yo'nalish", "yonalish"},
    "faculty": {"faculty", "fakultet"},
    "phone": {"phone", "telefon", "tel"},
    "email": {"email"},
}
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


@dataclass
class Access:
    """Bitta foydalanuvchining barcha huquqlari. Har so'rovda bazadan qayta o'qiladi."""
    uid: int
    is_super: bool = False
    student: object = None
    person: object = None
    roles: list = field(default_factory=list)

    @property
    def registered(self):
        return bool(self.is_super or self.student or self.person)

    @property
    def coord_keys(self):
        return [r["coord_key"] for r in self.roles if r["role"] == "coordinator"]

    @property
    def admin_faculties(self):
        """None — hamma fakultet, aks holda admin bo'lgan fakultetlar."""
        scopes = [r["faculty"] for r in self.roles if r["role"] == "admin"]
        return None if self.is_super or any(not s for s in scopes) else scopes

    @property
    def is_admin(self):
        return self.is_super or any(r["role"] == "admin" for r in self.roles)

    @property
    def is_full_admin(self):
        return self.is_admin and self.admin_faculties is None

    @property
    def has_desk(self):
        return self.is_admin or bool(self.coord_keys)

    @property
    def is_staff(self):
        return any(r["role"] in config.STAFF_ROLES for r in self.roles)

    @property
    def name(self):
        if self.person:
            return self.person["full_name"]
        return self.student["full_name"] if self.student else "Super admin"


async def access(uid) -> Access:
    acc = Access(uid, uid in config.SUPER_ADMINS)
    acc.student = await students.student_by_tg(uid)
    acc.person = await db.fetch_one("SELECT * FROM people WHERE telegram_id=? AND is_active=1", (uid,))
    if acc.person:
        acc.roles = await db.fetch_all("SELECT * FROM person_roles WHERE person_id=? ORDER BY id", (acc.person["id"],))
    return acc


async def upsert_user(user):
    await db.execute(
        """INSERT INTO users(telegram_id, full_name, username, created_at) VALUES (?,?,?,?)
           ON CONFLICT(telegram_id) DO UPDATE SET full_name=excluded.full_name, username=excluded.username""",
        (user.id, user.full_name, user.username, db.now_str()),
    )


# --- kodlar: bazada faqat xeshi saqlanadi, bir marta ishlaydi va muddati bor ---

def _hash(code) -> str:
    return hashlib.sha256(re.sub(r"[^A-Z0-9]", "", str(code or "").upper()).encode()).hexdigest()


async def issue_code(person_id) -> str:
    """Yangi kod beradi. Eski kod va bog'langan akkaunt darhol ishlamay qoladi."""
    raw = "".join(secrets.choice(ALPHABET) for _ in range(16))
    expires = (datetime.now(config.TZ) + timedelta(days=config.CODE_DAYS)).strftime(config.FMT)
    await db.execute("UPDATE people SET code_hash=?, code_expires=?, telegram_id=NULL WHERE id=?",
                     (_hash(raw), expires, person_id))
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


async def login(user, code):
    bad = UserError("Kod noto'g'ri, ishlatilgan yoki muddati tugagan. Super admindan yangi kod so'rang.")
    row = await db.fetch_one("SELECT * FROM people WHERE code_hash=? AND is_active=1", (_hash(code),))
    if not row or row["code_expires"] < db.now_str():
        raise bad
    if await db.fetch_one("SELECT 1 FROM people WHERE telegram_id=?", (user.id,)):
        raise UserError("Bu Telegram akkaunt boshqa xodimga bog'langan. Avval hisobdan chiqing.")
    await upsert_user(user)
    if not await db.execute_count(
        "UPDATE people SET telegram_id=?, code_hash=NULL, code_expires=NULL, last_login=? WHERE id=? AND code_hash=?",
        (user.id, db.now_str(), row["id"], row["code_hash"]),
    ):
        raise bad
    return row


async def logout(uid):
    await db.execute("UPDATE people SET telegram_id=NULL WHERE telegram_id=?", (uid,))


async def set_active(person_id, active):
    if not active:
        row = await db.fetch_one("SELECT telegram_id FROM people WHERE id=?", (person_id,))
        if row["telegram_id"]:
            # Bloklangan odamning rejalashtirilgan e'lonlari ham ketmasin
            await db.execute("UPDATE scheduled_messages SET status='cancelled' WHERE created_by=? AND status='pending'",
                             (row["telegram_id"],))
        await db.execute("UPDATE people SET telegram_id=NULL, code_hash=NULL WHERE id=?", (person_id,))
    await db.execute("UPDATE people SET is_active=? WHERE id=?", (int(active), person_id))


# --- ro'yxat ---

def role_title(r) -> str:
    if r["role"] == "coordinator":
        return r["direction"] or "Koordinator"
    title = config.ROLES.get(r["role"], r["role"])
    return f"{title}, {config.FACULTIES[r['faculty']]}" if r["role"] == "admin" and r["faculty"] else title


async def add_role(person_id, role, direction="", faculty=""):
    direction = " ".join(str(direction or "").split())[:100]
    faculty = config.faculty_code(faculty)
    if role not in config.ROLES:
        raise UserError("Rolni tanlang")
    if role == "coordinator" and len(direction) < 3:
        raise UserError("Koordinator uchun yo'nalishni yozing")
    if role != "coordinator":
        direction = ""
    if await db.fetch_one(
        "SELECT 1 FROM person_roles WHERE person_id=? AND role=? AND COALESCE(direction,'')=? AND COALESCE(faculty,'')=?",
        (person_id, role, direction, faculty if role == "admin" else ""),
    ):
        raise UserError("Bu rol allaqachon berilgan")
    await db.execute(
        "INSERT INTO person_roles(person_id, role, direction, coord_key, faculty) VALUES (?,?,?,?,?)",
        (person_id, role, direction or None, "c" + secrets.token_hex(5) if role == "coordinator" else None,
         (faculty or None) if role == "admin" else None),
    )


async def add_person(data) -> int:
    name = " ".join(str(data.get("full_name") or "").split())
    if not 3 <= len(name) <= 100:
        raise UserError("Ism va familiyani to'liq yozing")
    role = str(data.get("role") or "").strip().lower()
    role = next((k for k, title in config.ROLES.items() if title.lower() == role), role)
    if role not in config.ROLES:
        raise UserError("Rolni tanlang")
    if role == "coordinator" and len(str(data.get("direction") or "").strip()) < 3:
        raise UserError("Koordinator uchun yo'nalishni yozing")
    person_id = await db.execute(
        "INSERT INTO people(full_name, phone, email, faculty, created_at) VALUES (?,?,?,?,?)",
        (name, str(data.get("phone") or "").strip()[:30], str(data.get("email") or "").strip()[:100],
         config.faculty_code(data.get("faculty")), db.now_str()),
    )
    await add_role(person_id, role, data.get("direction"), data.get("faculty"))
    return person_id


async def import_csv(content: bytes) -> dict:
    result = {"added": 0, "updated": 0, "skipped": 0, "bad_rows": []}
    for number, data in students.read_csv(content, COLUMNS, ("full_name", "role")):
        exists = await db.fetch_one(
            """SELECT 1 FROM people p JOIN person_roles r ON r.person_id=p.id
               WHERE p.full_name=? AND COALESCE(r.direction,'')=?
                 AND (r.role=? OR r.role=?)""",
            (" ".join(data["full_name"].split()), data.get("direction", ""), data["role"].lower(),
             next((k for k, t in config.ROLES.items() if t.lower() == data["role"].lower()), "")),
        )
        try:
            if exists:
                result["updated"] += 1
            else:
                await add_person(data)
                result["added"] += 1
        except UserError:
            result["skipped"] += 1
            result["bad_rows"].append(number)
    result["bad_rows"] = result["bad_rows"][:20]
    return result


async def coordinators():
    return await db.fetch_all(
        """SELECT r.coord_key, r.direction, p.full_name, p.telegram_id, p.is_busy FROM person_roles r
           JOIN people p ON p.id=r.person_id WHERE r.role='coordinator' AND p.is_active=1 ORDER BY r.id""")


async def coordinator(key):
    return await db.fetch_one(
        """SELECT r.coord_key, r.direction, p.full_name, p.telegram_id, p.is_busy FROM person_roles r
           JOIN people p ON p.id=r.person_id WHERE r.coord_key=? AND p.is_active=1""", (key,))


async def staff():
    """Talaba yozishi mumkin bo'lgan xodimlar."""
    marks = ",".join("?" * len(config.STAFF_ROLES))
    rows = await db.fetch_all(
        f"""SELECT p.*, r.role FROM people p JOIN person_roles r ON r.person_id=p.id
            WHERE p.is_active=1 AND r.role IN ({marks}) ORDER BY p.id, r.id""", tuple(config.STAFF_ROLES))
    result = {}
    for r in rows:
        item = result.setdefault(r["id"], {
            "id": r["id"], "name": r["full_name"], "faculty": r["faculty"], "phone": r["phone"], "email": r["email"],
            "titles": [],
        })
        item["titles"].append(config.STAFF_ROLES[r["role"]])
    return [{**p, "position": ", ".join(p.pop("titles"))} for p in result.values()]
