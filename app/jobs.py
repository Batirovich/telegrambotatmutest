"""Fon ishlari: e'lonlar, eslatmalar, zaxira nusxa, eski ma'lumotlarni o'chirish."""
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from . import applications, broadcasts, config, db


async def backup() -> Path:
    folder = Path(config.BACKUP_DIR)
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / f"atmu-{datetime.now(config.TZ):%Y%m%d-%H%M%S}.db"
    await db.execute("VACUUM INTO ?", (str(path),))
    os.chmod(path, 0o600)
    for old in sorted(folder.glob("atmu-*.db"))[:-max(config.BACKUP_KEEP, 1)]:
        old.unlink()
    logging.info("Zaxira nusxa: %s", path)
    return path


async def forget():
    """RETENTION_DAYS berilgan bo'lsa, yakunlangan eski ariza va suhbatlarni o'chiradi."""
    if config.RETENTION_DAYS <= 0:
        return
    limit = (datetime.now(config.TZ) - timedelta(days=config.RETENTION_DAYS)).strftime(config.FMT)
    apps = await db.execute_count(
        "DELETE FROM applications WHERE status=? AND COALESCE(replied_at, created_at)<?", (applications.DONE, limit))
    chats = await db.execute_count("DELETE FROM conversations WHERE status='closed' AND updated_at<?", (limit,))
    if apps or chats:
        await db.audit(0, f"Muddati o'tgan yozuvlar o'chirildi: {apps} ariza, {chats} suhbat")


def start() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=config.TZ, job_defaults={"coalesce": True, "max_instances": 1})
    scheduler.add_job(broadcasts.process_due, "interval", seconds=20)
    scheduler.add_job(applications.remind, "interval", hours=1)
    scheduler.add_job(backup, "cron", hour=3, misfire_grace_time=3600)
    scheduler.add_job(forget, "cron", hour=3, minute=30, misfire_grace_time=3600)
    scheduler.start()
    return scheduler
