# ATMU bot

A Telegram bot, Mini App and desktop dashboard for a university. Students send applications and questions,
coordinators and staff answer them, admins send announcements, and a super admin manages everyone's access.
The interface is in Uzbek.

Started from [khudaykulovv/Atmu_bot](https://github.com/khudaykulovv/Atmu_bot), then rebuilt.

- [Get the right copy](#get-the-right-copy)
- [Run it on your computer](#run-it-on-your-computer)
- [Put it on a server](#put-it-on-a-server)
- [First steps in the app](#first-steps-in-the-app)
- [Roles](#roles) · [Signing in](#signing-in) · [Features](#features)
- [Settings](#settings) · [CSV files](#csv-files)
- [How it is built](#how-it-is-built) · [Security](#security) · [Limits and capacity](#limits-and-capacity)
- [Problems and fixes](#problems-and-fixes)

## Get the right copy

The current code is **only** in `Batirovich/telegrambotatmutest`. Downloading `khudaykulovv/Atmu_bot` gives the old version.

```bash
git clone https://github.com/Batirovich/telegrambotatmutest.git
cd telegrambotatmutest
```

Without git: open <https://github.com/Batirovich/telegrambotatmutest>, press **Code → Download ZIP**, and unpack it
into a **new, empty folder**. Do not unpack it over the old project.

**Check:** the new version has a folder called `app` and a folder called `deploy`. If you do not see them, you have the old code.

Already cloned the new repository earlier? Run `git pull` inside it.

**Moving from the old version:** stop the old bot, then copy its `.env` and `bot.db` into the new folder. On the first
start the database is upgraded, and a copy named `bot.db.before-upgrade-….db` is kept beside it. (This works for databases
made by earlier versions of this repository. The original `Atmu_bot` database is different: start fresh and use
[CSV files](#csv-files).)

## Run it on your computer

You need **Python 3.11 or newer** ([python.org/downloads](https://www.python.org/downloads/); on Windows tick
*Add python.exe to PATH*) and a free [ngrok](https://ngrok.com/download) account.

**1. Create a bot.** In Telegram open [@BotFather](https://t.me/BotFather), send `/newbot` and copy the token.
For testing, use a separate bot, not the one students use.

**2. Find your Telegram ID.** Send any message to [@userinfobot](https://t.me/userinfobot). It answers with a number.

**3. Open a public address.** Telegram only opens Mini Apps over HTTPS. In a terminal window run this and leave it open:

```bash
ngrok http 8080
```

Copy the `https://….ngrok-free.app` address it shows.

**4. Install.** In a second terminal, inside the project folder:

macOS / Linux
```bash
python3 --version        # must say 3.11 or higher
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Windows: double-click `run.bat`. The first time it installs everything and opens `.env` in Notepad.

**5. Fill in `.env`** (no spaces around `=`):

```
BOT_TOKEN=123456:your-token
ADMIN_IDS=your-telegram-id
WEBAPP_URL=https://your-address.ngrok-free.app
```

**6. Start.**

```bash
.venv/bin/python bot.py
```

Windows: `run.bat` again.

It is working when you see `Mini App serveri: http://127.0.0.1:8080`. Send `/start` to your bot and press
**Ilovani ochish**. Stop it with `Ctrl+C`.

**7. Optional: the desktop dashboard.** Send `/setdomain` to @BotFather, choose the bot, and send the ngrok address.
Then open that address in a normal browser and sign in with Telegram.

## Put it on a server

These steps are for a new **Ubuntu 24.04** server with at least 1 GB of memory (2 GB is comfortable).
You also need a domain; a university subdomain such as `bot.atmu.uz` is enough.

**1. Point the domain at the server.** Where the domain is managed, add an `A` record with the server's IP address.
Check it with `ping bot.example.uz`: it must show the server's IP.

**2. Connect and install the basics.**

```bash
ssh root@SERVER_IP
```
```bash
apt update && apt upgrade -y
apt install -y git python3-venv caddy ufw unattended-upgrades
```

**3. Turn on the firewall.** Only SSH and web traffic stay open.

```bash
ufw allow OpenSSH
ufw allow 80,443/tcp
ufw enable
```

**4. Create a separate user and download the code.** The bot never runs as root.

```bash
adduser --system --group --home /opt/atmu atmu
sudo -u atmu git clone https://github.com/Batirovich/telegrambotatmutest.git /opt/atmu
chmod 750 /opt/atmu
cd /opt/atmu
sudo -u atmu python3 -m venv .venv
sudo -u atmu .venv/bin/pip install --no-cache-dir -r requirements.txt
```

**5. Fill in the settings.** `WEBAPP_URL` is your domain, for example `https://bot.example.uz`.

```bash
sudo -u atmu cp .env.example .env
chmod 600 .env
nano .env
```

**6. Bring your data (optional).** Stop the bot on your computer first, then run this **on your computer**:

```bash
scp bot.db root@SERVER_IP:/opt/atmu/bot.db
```

and this on the server:

```bash
chown atmu:atmu /opt/atmu/bot.db
```

**7. Turn on HTTPS.** Put your domain in the file, then load it.

```bash
cp deploy/Caddyfile /etc/caddy/Caddyfile
nano /etc/caddy/Caddyfile
systemctl reload caddy
```

**8. Start the bot.** It also starts by itself after a crash or reboot.

```bash
cp deploy/atmu.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now atmu
```

**9. Check.** The first command should say `active (running)`, the second should print `ok`.

```bash
systemctl status atmu
curl https://bot.example.uz/health
```

**10. Allow dashboard sign-in.** Send `/setdomain` to @BotFather and give it your domain.

### Everyday commands

| What | Command |
|---|---|
| Watch the log | `journalctl -u atmu -f` |
| Restart | `systemctl restart atmu` |
| Stop | `systemctl stop atmu` |

**Update to the newest code**
```bash
cd /opt/atmu
sudo -u atmu git pull
sudo -u atmu .venv/bin/pip install --no-cache-dir -r requirements.txt
systemctl restart atmu
```

**Backups.** A copy of the database is made every night at 03:00 in `/opt/atmu/backups`, and the last 14 are kept.
They are on the same server, so also copy them somewhere else regularly. From your computer:

```bash
scp -r root@SERVER_IP:/opt/atmu/backups ./atmu-backups
```

**Restore a backup**
```bash
cd /opt/atmu
systemctl stop atmu
mv bot.db bot.db.broken
rm -f bot.db-wal bot.db-shm
sudo -u atmu cp backups/atmu-DATE.db bot.db
systemctl start atmu
```

## First steps in the app

As the super admin (your ID is in `ADMIN_IDS`), open the app and go to **Boshqaruv**:

1. **Talabalar bazasi → CSV yuklash:** upload the student list.
2. **Xodimlar va rollar:** add people one by one or by CSV.
3. Open each person and press **Yangi kod berish**. Send them the code privately.
4. **Savol va javoblar:** add answers to common questions.

## Roles

There are eight roles besides super admin. One person can have several and still signs in once.

| Role | What they can do |
|---|---|
| Student | Send applications, write to staff, read contacts and FAQ |
| Teacher, tutor, curator, dean, vice-rector | Answer students who write to them |
| Coordinator | Answer applications in their direction; message people who applied to them; statistics; export |
| Admin | The same for every direction, plus announcements. With a faculty chosen: only that faculty's students. Without one: everyone, plus FAQ |
| Super admin | Everything, plus student database, approvals, roles, codes and the action log |

Super admins are set only in the server's `.env`, never from inside the app.

## Signing in

There are no passwords.

**Students, once:** they share their phone with Telegram's own button (it cannot be typed), then enter their student ID and
name. If the ID **and** phone match the student database, the account opens at once. Otherwise the super admin approves or
rejects it. One student ID works with one Telegram account; the super admin can disconnect an old one.

**Everyone else:** a personal code from the super admin. It is shown once, works once, and expires after 7 days.
A new code disconnects the old account.

**In a computer browser:** Telegram's login button. The rights are the same as in the app. The session lasts 12 hours.

## Features

- **Applications** with an optional file up to 10 MB. Written or ready-made replies, full reply history, search, status filters.
- **Reminders** when an application has waited more than 48 hours, to the coordinator and super admins.
- **Conversations** between a student and a staff member, in the app or by replying to the notification in chat.
- **Announcements** by faculty, group or role; now, later, daily or weekly; with a picture and a button. Shows how many arrived.
- **FAQ** that students see before writing.
- **Dashboard:** waiting and late applications, average answer time, numbers by direction and faculty, CSV export.
- **"Darsdaman"** tells students that a coordinator is in class.
- **Error alerts** to super admins in Telegram, nightly backups, light and dark themes.

The chat itself only opens the app and delivers notifications.

## Settings

All in `.env`. Restart the bot after changing them.

| Variable | Meaning | Default |
|---|---|---|
| `BOT_TOKEN` | Token from @BotFather | required |
| `ADMIN_IDS` | Super admins' Telegram IDs, separated by commas | empty |
| `WEBAPP_URL` | Public `https://` address | required |
| `PORT`, `WEB_HOST` | Where the web server listens | `8080`, `127.0.0.1` |
| `DB_PATH` | Database file | `bot.db` |
| `BACKUP_DIR`, `BACKUP_KEEP` | Backup folder and number of copies | `backups`, `14` |
| `CODE_DAYS` | Days a personal code stays valid | `7` |
| `REMIND_HOURS` | Hours before an unanswered application is "late" | `48` |
| `RETENTION_DAYS` | Delete finished applications and closed conversations after this many days; `0` keeps them | `0` |

## CSV files

Save as **CSV UTF-8**. Commas, semicolons and tabs work. In Excel format ID and phone columns as **Text**, or phones turn into
`9.98E+11` and those rows are skipped. Uploading again never deletes anyone.

**Students** ([example](students.example.csv)): `student_id` and `full_name` are required; `phone`, `group`, `faculty` are
optional. Without a phone the student needs manual approval. Existing IDs are updated.

**Staff** ([example](people.example.csv)): `full_name` and `role` are required. `role` is one of `teacher`, `tutor`, `curator`,
`dean`, `vice_dean`, `coordinator`, `admin`. A coordinator also needs `direction`. `faculty` is `it` or `social`.
People already in the list are left as they are. If a file called `people.csv` is in the project folder when the database is
still empty, it is loaded automatically.

The faculties themselves are listed at the top of [app/config.py](app/config.py).

## How it is built

One Python process runs the bot, the web server and the background jobs, with one SQLite database.

| Path | Contents |
|---|---|
| `bot.py` | Starts everything |
| `app/config.py` | Settings, roles, faculties |
| `app/db.py` | Tables, automatic upgrades, query helpers |
| `app/people.py` | Staff, roles, codes, permissions |
| `app/students.py` | Registration and student database |
| `app/applications.py`, `conversations.py`, `broadcasts.py` | The three main features |
| `app/chat.py` | What the bot does in chat |
| `app/web.py` | API, browser sign-in, page |
| `app/jobs.py` | Announcement queue, reminders, backups |
| `app/limits.py`, `notify.py` | Request limits, Telegram messages and error alerts |
| `static/` | Interface: plain HTML, CSS, JavaScript, no build step |
| `deploy/` | Server files for systemd and Caddy |
| `tests/` | Tests |

**Tables:** `users`, `students`, `registrations`, `people`, `person_roles`, `applications`, `application_replies`,
`conversations`, `conversation_messages`, `scheduled_messages`, `faq`, `audit_log`.

**Tests** use a temporary database and a fake Telegram, so they never touch real data:

```bash
.venv/bin/python tests/test_app.py
.venv/bin/python tests/test_upgrade.py
```

## Security

- Every request carries Telegram's signature or a signed session, and rights are read from the database each time, so blocking
  someone works at once.
- Codes are stored only as hashes. Sign-in, applications, messages and uploads are limited per person.
- Coordinators and faculty admins see only their own applications and can message only their own audience.
- Super admin changes, announcements and exports are written to the action log.
- Never commit `.env`, `bot.db`, `backups/` or real CSV files; `.gitignore` excludes them. Backups are not encrypted, so keep copies private.
- If the token leaks, send `/revoke` to @BotFather and put the new one in `.env`. This also ends all browser sessions.
- Super admins should turn on two-step verification in Telegram: whoever controls that account controls the bot.

## Limits and capacity

- Measured on an Apple M1 with 20,000 students and 40,000 applications, with Telegram simulated: about 4,700 page requests and
  1,400 new applications per second, no errors with 200 requests at once. A small server will be slower.
- Announcements go out at up to 25 per second, because Telegram allows about 30. 10,000 students take about 7 minutes.
- Run only one copy. SQLite and the in-memory limits are meant for a single server.
- If the server stops in the middle of an announcement, it is marked as interrupted and not sent again, so nobody gets it twice.

## Problems and fixes

| What you see | What to do |
|---|---|
| `BOT_TOKEN topilmadi` or `WEBAPP_URL topilmadi` | Fill in `.env`. It must be named exactly `.env`, not `.env.txt`, and be next to `bot.py` |
| `Conflict: terminated by other getUpdates` | The bot is running twice, perhaps on another computer. Stop one |
| `Unauthorized` | The token is wrong or was revoked |
| The app opens an empty or ngrok error page | ngrok was restarted and has a new address. Update `WEBAPP_URL`, restart the bot, send `/start` again |
| No **Boshqaruv** tab | Your ID is not in `ADMIN_IDS`. Fix it and restart |
| Browser shows "Bot domain invalid" | Send `/setdomain` to @BotFather with exactly your domain |
| `address already in use` | Something else uses port 8080. Stop it or change `PORT` |
| `python3: command not found` or `SyntaxError` | Install Python 3.11 or newer |
| Still the old chat buttons | You are running the old code. See [Get the right copy](#get-the-right-copy) |

The original project has no licence. Agree with its author before redistributing this code.
