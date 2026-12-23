# ATMU bot

A Telegram bot and Mini App for a university: students send applications and questions, coordinators and
staff answer them, and a super admin manages accounts. The interface is in Uzbek.

Started from [khudaykulovv/Atmu_bot](https://github.com/khudaykulovv/Atmu_bot), then ported to aiogram 3 and extended.

## Contents
- [Roles](#roles)
- [Signing in](#signing-in)
- [Student database](#student-database)
- [Features](#features)
- [Setup](#setup)
- [Settings](#settings)
- [Project structure](#project-structure)
- [Database tables](#database-tables)
- [API](#api)
- [Security](#security)
- [Tests](#tests)
- [Known limits](#known-limits)

## Roles

| Role | Gets access by | Can do |
|---|---|---|
| Student | One-time registration | Send applications, message staff, see contacts |
| Teacher | Personal code | Answer students who write to them |
| Staff (tutor, curator, dean, vice-rector) | Personal code | Answer students who write to them |
| Coordinator | Personal code | Answer applications in their direction, send announcements, see statistics, export CSV |
| Admin | A coordinator promoted by the super admin | Same as a coordinator, but for every direction |
| Super admin | Telegram ID listed in `ADMIN_IDS` | Everything an admin can, plus student database, registrations, roles, codes and the action log |

Nobody can become super admin from inside the app. It is set only in the server's `.env`.

## Signing in

There are no passwords. Telegram signs every request with the user's Telegram ID, and the server checks that signature.

**Students, first time only**
1. Share their phone number with Telegram's own button. It cannot be typed, so it is always the account's real number.
2. Enter their student ID and name.
3. If the student ID **and** phone match the student database, the account opens immediately.
   Otherwise the request goes to the super admin, who sees the reason and approves or rejects it.

After that they are recognised automatically, and their name and phone are added to applications for them.

One student ID works with one Telegram account. If a student changes account, the super admin opens
**Boshqaruv → Talabalar bazasi**, selects the student and disconnects the old one.

**Teachers, staff and coordinators** enter the personal code they got from the super admin. A code is like a
password: it works for one Telegram account, and issuing a new one disconnects the old account.

## Student database

In the app: **Boshqaruv → Talabalar bazasi**. Add students one at a time or upload a CSV file.

| Column | Required | Also accepted as |
|---|---|---|
| `student_id` | yes | `id`, `talaba id` |
| `full_name` | yes | `fio`, `ism`, `name` |
| `phone` | no, but needed for automatic approval | `telefon`, `tel` |
| `group` | no | `guruh` |
| `faculty` | no | `fakultet` |

See [students.example.csv](students.example.csv) (invented data). Commas, semicolons and tabs all work.

- In Excel, format the ID and phone columns as **Text**, then save as **CSV UTF-8**. Otherwise Excel can turn
  phones into `9.98E+11`; such rows are skipped and reported.
- Uploading again updates existing students and adds new ones. It never deletes anyone or disconnects accounts,
  and blank cells keep the old value.

## Features

- **Applications:** a student picks a coordinator, writes a text and can attach a file up to 10 MB. The coordinator
  gets a chat notification and replies with one tap. The student sees the status in the app and gets a message.
- **Conversations:** private threads between a student and a teacher or staff member, in the app or by replying in chat.
- **Announcements:** text, picture and link button; for everyone or one role; now, at a set time, daily or weekly.
- **"Darsdaman" mode:** tells students that a coordinator is in class and may answer late.
- **Statistics and CSV export** for coordinators.
- **Action log** of what super admins changed.
- **Light and dark** themes that follow Telegram.

Chat commands: `/start`, `/cancel`, and for super admins `/codes` and `/newcode <login>`.

## Setup

Needs Python 3.10 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env`, then run:

```bash
.venv/bin/python bot.py
```

Run only one copy at a time; a second one causes Telegram `Conflict` errors.

### Mini App address

Telegram opens Mini Apps only over public HTTPS. For testing from your computer:

1. Run `ngrok http 8080` in a second terminal.
2. Put its `https://...` address in `.env` as `WEBAPP_URL`.
3. Restart the bot and send it `/start`.

With `WEBAPP_URL` empty the bot falls back to chat buttons. Registration works there too, but the super admin
panel is only in the Mini App.

### Production

Use a server that stays on, a fixed HTTPS domain that forwards to the app's port, and a disk that survives
restarts, because all data is in the SQLite file. Back that file up regularly. Do not run several copies.

## Settings

| Variable | Meaning |
|---|---|
| `BOT_TOKEN` | Token from @BotFather. Required |
| `ADMIN_IDS` | Super admins' numeric Telegram IDs, separated by commas |
| `WEBAPP_URL` | Public `https://` address of the Mini App |
| `PORT` | Local web port, default `8080` |
| `WEB_HOST` | Default `127.0.0.1`; some hosts need `0.0.0.0` |
| `DB_PATH` | Database file, default `bot.db` |

## Project structure

| File | Contents |
|---|---|
| `bot.py` | Start-up, chat handlers, notifications, announcements, first-run staff list |
| `accounts.py` | Registration rules, student database, CSV import |
| `webapp.py` | Mini App server and API |
| `db.py` | Tables, automatic upgrades, query helpers |
| `static/` | The Mini App: plain HTML, CSS and JavaScript, no build step |
| `tests/` | Tests that run without Telegram |

The bot and the web server run in one process and share one database. The coordinators and staff listed in `bot.py`
are added on the first start; after that, manage people in the app.

## Database tables

| Table | Contents |
|---|---|
| `users` | Everyone who opened the bot: Telegram ID, name, phone, role |
| `students` | The student database and which Telegram account each one is connected to |
| `registrations` | Requests waiting for approval, or rejected |
| `coordinators`, `staff` | People with codes. Teachers are in `staff` with position `teacher` |
| `applications` | Applications, status and reply |
| `tickets`, `ticket_messages` | Conversations |
| `scheduled_messages` | Planned announcements |
| `audit_log` | Super admin actions |

Missing tables and columns are added automatically at start-up.

## API

Every `/api/` request needs `Authorization: tma <Telegram initData>`.

| Path | Access |
|---|---|
| `me`, `register`, `login` | Anyone inside Telegram |
| `directory`, `logout`, `applications/mine`, `POST applications`, `tickets/mine`, `POST tickets` | Registered users |
| `tickets/{id}`, `.../messages`, `.../close` | Participants only; closing is for staff |
| `tickets` | Teachers and staff |
| `applications`, `.../reply`, `.../file`, `stats`, `busy`, `export`, `broadcasts` | Coordinators |
| `admin/overview`, `admin/registrations`, `admin/students`, `admin/people`, `admin/log` | Super admins |

## Security

- Never commit `.env`, `bot.db` or a real student list. `.gitignore` excludes them, including every CSV except the example.
- If the bot token leaks, revoke it in @BotFather and update `.env`.
- Sessions expire after 24 hours and permissions are checked on the server for every request.
- Registration never tells a stranger whether a student ID exists or is already in use.
- `bot.py` contains staff names, phones and emails that registered users can see. Keep the repository private
  unless those people agree to publish them.

## Tests

```bash
.venv/bin/python tests/test_chat.py
.venv/bin/python tests/test_api.py
```

They use a temporary database and a fake Telegram, so they never touch real data or send messages.

## Known limits

- Chat steps in progress are kept in memory, so a restart cancels an unfinished form.
- SQLite suits one server. Several servers would need a different database.
- The upstream project has no licence. Get its author's permission before publishing or redistributing this code.
