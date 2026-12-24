"""API, chat, ruxsatlar va fon ishlari (Telegramsiz): python tests/test_app.py"""
import asyncio
import hashlib
import hmac
import json
import os
import sqlite3
import sys
import tempfile
import time
import urllib.parse as U

TMP = tempfile.mkdtemp()
TOKEN, DB = "123456:TEST", TMP + "/test.db"
os.environ.update(BOT_TOKEN=TOKEN, ADMIN_IDS="1", DB_PATH=DB, WEBAPP_URL="https://example.test", PORT="8099",
                  BACKUP_DIR=TMP + "/backups", BACKUP_KEEP="2", RETENTION_DAYS="30", CODE_DAYS="7", REMIND_HOURS="48")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import aiohttp
from aiogram import types as T
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import GetMe, SendDocument, SendMessage, SendPhoto

from app import applications, broadcasts, db, jobs, limits, notify, web
from app.chat import dp

sent, blocked, bad = [], set(), 0


class FakeTelegram(BaseSession):
    async def close(self): pass
    async def stream_content(self, *a, **k): yield b""

    async def make_request(self, bot, m, timeout=None):
        sent.append(m)
        if isinstance(m, GetMe):
            return T.User(id=9, is_bot=True, first_name="Bot", username="atmu_test_bot")
        if isinstance(m, (SendMessage, SendPhoto, SendDocument)):
            if m.chat_id in blocked:
                raise TelegramForbiddenError(m, "blocked")
            extra = {}
            if isinstance(m, SendPhoto): extra["photo"] = [T.PhotoSize(file_id="PH", file_unique_id="p", width=1, height=1)]
            if isinstance(m, SendDocument): extra["document"] = T.Document(file_id="DOC", file_unique_id="d")
            return T.Message(message_id=len(sent), date=int(time.time()), chat=T.Chat(id=m.chat_id, type="private"), **extra)
        return True


notify.bot.session = FakeTelegram()


def init(uid, name="Ali", token=TOKEN, age=0):
    d = {"auth_date": str(int(time.time()) - age), "query_id": "q", "user": json.dumps({"id": uid, "first_name": name})}
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    d["hash"] = hmac.new(key, "\n".join(f"{a}={d[a]}" for a in sorted(d)).encode(), hashlib.sha256).hexdigest()
    return U.urlencode(d)


def widget(uid, token=TOKEN, age=0):
    d = {"id": str(uid), "first_name": "Super", "auth_date": str(int(time.time()) - age)}
    key = hashlib.sha256(token.encode()).digest()
    d["hash"] = hmac.new(key, "\n".join(f"{a}={d[a]}" for a in sorted(d)).encode(), hashlib.sha256).hexdigest()
    return d


def check(name, ok, info=""):
    global bad
    print("PASS" if ok else "FAIL", name, "" if ok else info)
    bad += not ok


def got(uid, text=""):
    return any(getattr(m, "chat_id", 0) == uid and text in (getattr(m, "text", "") or "") for m in sent)


def form(**fields):
    f = aiohttp.FormData()
    for k, v in fields.items():
        f.add_field(k, v[0], filename=v[1], content_type=v[2]) if isinstance(v, tuple) else f.add_field(k, v)
    f._is_multipart = True
    return f


async def message(uid, text=None, **extra):
    m = T.Message(message_id=1, date=int(time.time()), chat=T.Chat(id=uid, type="private"),
                  from_user=T.User(id=uid, is_bot=False, first_name="U"), text=text, **extra)
    await dp.feed_update(notify.bot, T.Update(update_id=1, message=m))


async def tap(uid, data):
    m = T.Message(message_id=1, date=int(time.time()), chat=T.Chat(id=uid, type="private"), text="x")
    call = T.CallbackQuery(id="1", from_user=T.User(id=uid, is_bot=False, first_name="U"), chat_instance="1", data=data, message=m)
    await dp.feed_update(notify.bot, T.Update(update_id=1, callback_query=call))


async def main():
    await db.init()
    runner = await web.start()
    limits.RULES["any"] = (10 ** 6, 60)
    base = "http://127.0.0.1:8099"
    async with aiohttp.ClientSession(base, cookie_jar=aiohttp.DummyCookieJar()) as s:
        async def q(uid, path, data=None, form=None, auth=None, headers=None):
            headers = headers or {"Authorization": "tma " + (init(uid) if auth is None else auth)}
            method = "GET" if data is None and form is None else "POST"
            async with s.request(method, "/api/" + path, headers=headers, json=data, data=form) as r:
                return r.status, await r.json()

        async def add(name, role, uid, **extra):
            _, r = await q(1, "admin/people", {"full_name": name, "role": role, **extra})
            c, _ = await q(uid, "login", {"code": r["code"].lower().replace("-", " ")})
            check(f"login {role}", c == 200, r)
            return r["code"]

        # kirish
        for name, auth in (("none", ""), ("forged", init(1, token="9:X")), ("expired", init(1, age=90000))):
            c, _ = await q(1, "me", auth=auth); check("auth " + name, c == 401, c)
        for path in ("/bot.py", "/.env", "/bot.db", "/..%2f.env", "/app/config.py"):
            async with s.get(path) as r: check("not served " + path, r.status == 404, r.status)
        async with s.get("/") as r: check("index headers", r.status == 200 and "Content-Security-Policy" in r.headers)
        async with s.get("/health") as r: check("health", r.status == 200)

        # brauzer sessiyasi
        async with s.get("/auth/telegram", params=widget(1), allow_redirects=False) as r:
            cookie = r.cookies["atmu_session"]
            check("browser login", r.status == 302 and cookie["httponly"] and cookie["secure"] and cookie["samesite"] == "Lax", r.status)
        for name, w in (("forged", widget(1, token="9:X")), ("old", widget(1, age=700)), ("changed", {**widget(50), "id": "1"})):
            async with s.get("/auth/telegram", params=w, allow_redirects=False) as r: check("browser login refused " + name, r.status == 403, r.status)
        ck = {"Cookie": "atmu_session=" + cookie.value}
        c, j = await q(0, "me", headers=ck); check("session works", c == 200 and j["is_super"], j)
        c, _ = await q(0, "admin/people", {}, headers=ck); check("cookie write without origin refused", c == 403, c)
        c, _ = await q(0, "admin/people", {}, headers={**ck, "Origin": "https://evil.test"}); check("cookie write from other site refused", c == 403, c)
        c, _ = await q(0, "admin/people", {}, headers={**ck, "Origin": "https://example.test"}); check("cookie write from own page", c == 400, c)
        c, _ = await q(0, "me", headers={"Cookie": "atmu_session=1." + cookie.value.split(".", 1)[1].replace(".", "0.")}); check("changed session refused", c == 401, c)
        c, _ = await q(0, "me", headers={"Cookie": "atmu_session=" + web.make_session(50).replace("50.", "1.", 1)}); check("other id refused", c == 401, c)

        # talabalar
        c, j = await q(50, "me"); check("new user", c == 200 and not j["registered"], j)
        for path in ("directory", "faq", "applications/mine", "tickets/mine"):
            c, _ = await q(50, path); check("unregistered denied " + path, c == 403, c)
        rows = ("\ufeffTalaba ID;FIO;Guruh;Telefon;Fakultet\nS-1;Ali Valiyev;IT-21;90 123 45 67;IT\nS-2;Nodira Karimova;SO-22;;Ijtimoiy fanlar\n"
                "S-3;Excel Buzgan;IT-22;9,98901E+11;\nS-4;Bloklagan Talaba;IT-21;900000053;IT\n;Yo'q;;;\n").encode()
        c, _ = await q(50, "admin/students/import", form=form(file=(rows, "a.csv", "text/csv"))); check("import denied", c == 403, c)
        c, j = await q(1, "admin/students/import", form=form(file=(rows, "a.csv", "text/csv")))
        check("import", j == {"added": 3, "updated": 0, "skipped": 2, "bad_rows": [4, 6]}, j)

        async def register(uid, phone, sid, name="Ism Familiya"):
            await message(uid, contact=T.Contact(phone_number=phone, first_name="x", user_id=uid))
            return await q(uid, "register", {"student_id": sid, "full_name": name})
        c, _ = await q(50, "register", {"student_id": "S-1", "full_name": "Ali"}); check("phone needed first", c == 400, c)
        await message(50, contact=T.Contact(phone_number="998901234567", first_name="x", user_id=77))
        check("foreign contact refused", not (await q(50, "me"))[1]["phone"])
        c, j = await register(50, "+998901234567", "s-1"); check("auto registered", j == {"status": "active"}, j)
        c, j = await register(53, "998900000053", "S-4"); check("second registered", j == {"status": "active"}, j)
        sent.clear(); c, j = await register(51, "998900000051", "S-2", "Nodira"); check("no phone in db -> pending", j == {"status": "pending"} and got(1), j)
        c, j = await q(1, "admin/overview"); c, _ = await q(1, f"admin/registrations/{j['pending'][0]['id']}/approve", {}); check("approve", c == 200, c)
        c, j = await q(1, "admin/students?q=%25"); check("wildcard is literal", j == [], j)

        blocked.add(53)  # botni bloklagan talaba

        # odamlar va rollar
        for path in ("overview", "students", "people", "log"):
            c, _ = await q(50, "admin/" + path); check("admin denied " + path, c == 403, c)
        code = await add("Timur Koordinator", "coordinator", 10, direction="Kibersport")
        await add("Boshqa Koordinator", "coordinator", 11, direction="Sport")
        await add("IT Dekan", "dean", 20, faculty="it")
        await add("Bosh Admin", "admin", 30)
        await add("IT Admin", "admin", 31, faculty="it")
        c, _ = await q(66, "login", {"code": code}); check("code works once", c == 400, c)
        row = await db.fetch_one("SELECT * FROM people WHERE telegram_id=10")
        check("code not stored", row["code_hash"] is None and code not in open(DB, "rb").read().decode("latin1"))
        _, r = await q(1, "admin/people", {"full_name": "Kech Qolgan", "role": "teacher"})
        await db.execute("UPDATE people SET code_expires='2020-01-01 00:00:00' WHERE full_name='Kech Qolgan'")
        c, _ = await q(66, "login", {"code": r["code"]}); check("expired code refused", c == 400, c)
        for i in range(10): c, _ = await q(67, "login", {"code": "X"})
        check("login attempts limited", c == 429, c)
        c, _ = await q(1, "admin/people", {"full_name": "Hacker X", "role": "super_admin"}); check("unknown role refused", c == 400, c)
        c, j = await q(1, "admin/people"); who = {p["name"]: p for p in j["items"]}
        check("codes never listed", "code_hash" not in str(j) and code not in str(j))
        c, _ = await q(1, f"admin/people/{who['Timur Koordinator']['id']}/roles", {"role": "teacher"}); check("second role", c == 200, c)
        c, j = await q(10, "me"); check("two roles, one login", j["desk"] and j["staff"] and len(j["person"]["roles"]) == 2, j)
        for uid in (10, 20, 30, 31):
            c, _ = await q(uid, "admin/people"); check(f"not super admin {uid}", c == 403, c)
        csv_people = "full_name,role,direction,faculty\nCSV Odam,Koordinator,Musiqa,\nCSV Ustoz,teacher,,IT\nXato,yoq,,\n".encode()
        for want in ((2, 0, 1), (0, 2, 1)):
            c, j = await q(1, "admin/people/import", form=form(file=(csv_people, "p.csv", "text/csv")))
            check("people import", (j["added"], j["updated"], j["skipped"]) == want, j)

        # arizalar
        c, d = await q(50, "directory"); keys = {x["role"]: x["key"] for x in d["coordinators"]}
        c, _ = await q(50, "applications", form=form(coord_key="zzz", note="Salom")); check("bad coordinator", c == 400, c)
        c, _ = await q(50, "applications", form=form(coord_key=keys["Kibersport"], note="")); check("empty note refused", c == 400, c)
        sent.clear(); c, j = await q(50, "applications", form=form(coord_key=keys["Kibersport"], note="Salom <b>", name="Soxta")); check("apply", c == 200 and got(10, "&lt;b&gt;"), j)
        row = await db.fetch_one("SELECT * FROM applications"); check("identity from profile", row["student_name"] == "Ali Valiyev", dict(row))
        c, _ = await q(50, "applications", form=form(coord_key=keys["Kibersport"], note="Fayl bilan", file=(b"PDF", "a.pdf", "application/pdf"))); check("apply with file", c == 200, c)
        c, _ = await q(51, "applications", form=form(coord_key=keys["Sport"], note="Ijtimoiydan")); check("apply other", c == 200, c)
        c, _ = await q(51, "applications", form=form(coord_key=keys["Sport"], note="Katta", file=(b"x" * (12 << 20), "a.bin", "application/octet-stream"))); check("too big", c == 413, c)
        for uid, n in ((1, 3), (30, 3), (31, 2), (10, 2), (11, 1)):
            c, j = await q(uid, "applications"); check(f"sees only own scope {uid}", len(j["items"]) == n and j["counts"]["wait"] == n, j)
        for uid in (50, 20):
            c, _ = await q(uid, "applications"); check(f"no desk {uid}", c == 403, c)
        c, j = await q(10, "applications?q=ali%20val"); check("search", len(j["items"]) == 2, j)
        c, j = await q(10, "applications?status=done&page=-1"); check("odd page", c == 200 and j["items"] == [], j)
        for uid in (11, 50, 20):
            c, _ = await q(uid, "applications/1/reply", {"text": "x", "status": "done"}); check(f"foreign reply denied {uid}", c in (400, 403), c)
        c, _ = await q(31, "applications/3/reply", {"text": "x", "status": "done"}); check("faculty admin limited", c == 400, c)
        sent.clear(); c, _ = await q(10, "applications/1/reply", {"text": "Ertaga <keling>", "status": "work"}); check("written reply", c == 200 and got(50, "Ertaga &lt;keling&gt;"), c)
        c, _ = await q(10, "applications/1/reply", {"text": "x", "status": "boshqa"}); check("bad status", c == 400, c)
        await tap(11, "qrep:1:solved"); check("foreign button denied", (await db.fetch_one("SELECT status FROM applications WHERE id=1"))[0] == applications.WORK)
        await tap(10, "qrep:1:solved"); c, j = await q(50, "applications/mine/1")
        check("button reply and history", j["status"] == "Hal qilindi" and len(j["replies"]) == 2, j)
        c, _ = await q(51, "applications/mine/1"); check("foreign application hidden", c == 403, c)
        c, j = await q(10, "stats"); check("stats", j["total"] == 2 and j["waiting"] == 1 and j["hours"] is not None, j)
        c, _ = await q(10, "applications/2/file", {}); check("file to chat", c == 200, c)
        await db.execute("UPDATE applications SET message_text='=1+1' WHERE id=2"); sent.clear()
        c, _ = await q(10, "export", {}); text = sent[-1].document.data.decode("utf-8-sig")
        check("export scoped and safe", c == 200 and "'=1+1" in text and "Ijtimoiydan" not in text, text)

        # e'lonlar
        c, j = await q(10, "broadcasts"); check("coordinator targets", list(j["targets"]) == ["dir:" + keys["Kibersport"]], j)
        c, _ = await q(10, "broadcasts", form=form(text="x", target="all")); check("coordinator cannot reach all", c == 403, c)
        c, j = await q(31, "broadcasts"); check("faculty admin targets", set(j["targets"]) == {"faculty:it", "group:IT-21"}, j)
        c, _ = await q(31, "broadcasts", form=form(text="x", target="faculty:social")); check("faculty admin limited target", c == 403, c)
        c, _ = await q(50, "broadcasts", form=form(text="x", target="all")); check("student denied", c == 403, c)
        c, _ = await q(30, "broadcasts", form=form(text="IT uchun", target="faculty:it")); sent.clear(); await broadcasts.process_due()
        m = await db.fetch_one("SELECT * FROM scheduled_messages"); check("faculty broadcast", got(50, "IT uchun") and not got(51) and (m["sent_count"], m["fail_count"], m["status"]) == (1, 1, "done"), dict(m))
        c, _ = await q(30, "broadcasts", form=form(text="Hafta", target="all", send_at="2099-01-01T09:00", repeat="weekly")); check("schedule", c == 200, c)
        c, _ = await q(30, "broadcasts", form=form(text="x", target="all", send_at="2020-01-01T09:00")); check("past refused", c == 400, c)
        await db.execute("UPDATE scheduled_messages SET send_at='2026-01-01 09:00:00' WHERE id=2"); await broadcasts.process_due()
        m = await db.fetch_one("SELECT * FROM scheduled_messages WHERE id=2"); check("weekly moved on", m["status"] == "pending" and m["send_at"] > db.now_str() and m["send_at"].endswith("09:00:00"), dict(m))
        c, _ = await q(10, "broadcasts/2/cancel", {}); check("foreign cancel denied", c == 400, c)

        # suhbatlar
        staff_id = next(x["id"] for x in d["staff"] if x["name"] == "IT Dekan")
        sent.clear(); c, j = await q(50, "tickets", {"staff_id": staff_id, "text": "Savolim bor"}); check("conversation", c == 200 and got(20, "#T1"), j)
        for uid in (66, 51, 1):
            c, _ = await q(uid, "tickets/1"); check(f"stranger denied {uid}", c in (400, 403), c)
        note = T.Message(message_id=5, date=int(time.time()), chat=T.Chat(id=20, type="private"), text="🎫 #T1\nsavol")
        await message(20, "Marhamat", reply_to_message=note); c, j = await q(50, "tickets/1"); check("reply from chat", len(j["messages"]) == 2 and not j["messages"][1]["mine"], j)
        await message(51, "Begona", reply_to_message=note); c, j = await q(50, "tickets/1"); check("stranger chat reply denied", len(j["messages"]) == 2, j)
        c, _ = await q(50, "tickets/1/close", {}); check("student close denied", c == 400, c)
        await tap(20, "cls_1"); c, _ = await q(50, "tickets/1/messages", {"text": "yana"}); check("closed", c == 400, c)

        # savollar
        c, _ = await q(31, "faq", {"question": "Savol?", "answer": "Javob"}); check("faculty admin no faq", c == 403, c)
        c, _ = await q(30, "faq", {"question": "Savol?", "answer": "Javob"}); c, j = await q(50, "faq"); check("faq", j[0]["answer"] == "Javob", j)

        # fon ishlari
        await db.execute("UPDATE applications SET created_at='2026-01-01 00:00:00' WHERE id=2"); sent.clear()
        await applications.remind(); first = got(10, "#AR-102") and got(1); sent.clear(); await applications.remind(); check("remind once", first and not sent)
        for _ in range(3): path = await jobs.backup(); await asyncio.sleep(1.05)
        copy = sqlite3.connect(path); check("backup", copy.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 3 and len(list(path.parent.glob("*"))) == 2 and oct(path.stat().st_mode)[-3:] == "600"); copy.close()
        await db.execute("UPDATE applications SET replied_at='2020-01-01 00:00:00' WHERE id=1"); await jobs.forget()
        check("retention keeps unfinished", [r[0] for r in await db.fetch_all("SELECT id FROM applications ORDER BY id")] == [2, 3] and not await db.fetch_all("SELECT 1 FROM application_replies"))

        # bloklash darhol ishlaydi
        c, _ = await q(1, f"admin/people/{who['Timur Koordinator']['id']}/active", {"value": False}); c, _ = await q(10, "stats"); check("blocked at once", c == 403, c)
        c, j = await q(1, "admin/log"); check("log", len(j) > 10 and code not in str(j), j)
        await message(99, "/start"); check("/start opens app", "web_app" in str(sent[-1]))
        limits.RULES["any"] = (3, 60)
        for _ in range(5): c, _ = await q(500, "me")
        check("request flood limited", c == 429, c)
    await runner.cleanup()


async def run():
    try:
        await main()
    finally:
        await db.close()  # aks holda baza oqimi jarayonni ochiq qoldiradi
    print("Failures:", bad)
    sys.exit(bool(bad))


if __name__ == "__main__":
    asyncio.run(run())
