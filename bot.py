"""ATMU bot: botni, Mini App serverini va fon ishlarini bitta jarayonda ishga tushiradi."""
import asyncio
import logging
from pathlib import Path

from aiogram import types

from app import broadcasts, config, db, jobs, notify, people, web
from app.chat import dp


async def main():
    await db.init()
    await broadcasts.recover()
    first_list = Path("people.csv")
    if first_list.exists() and not await db.fetch_one("SELECT 1 FROM people"):
        logging.info("people.csv yuklandi: %s", await people.import_csv(first_list.read_bytes()))
    logging.getLogger().addHandler(notify.AlertHandler())
    scheduler = jobs.start()
    runner = await web.start()
    try:
        await notify.bot.set_chat_menu_button(
            menu_button=types.MenuButtonWebApp(text="Ochish", web_app=types.WebAppInfo(url=config.WEBAPP_URL)))
        await notify.bot.delete_webhook()
        await dp.start_polling(notify.bot)
    finally:
        scheduler.shutdown(wait=False)
        await runner.cleanup()
        await db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    asyncio.run(main())
