"""Telegramga xabar yuborish va xatolik signallari."""
import asyncio
import logging
import time

from aiogram import Bot, types
from aiogram.exceptions import TelegramAPIError

from . import config

bot = Bot(config.TOKEN)
log = logging.getLogger("atmu")


def open_app(*rows):
    """Ilovani ochish tugmasi va uning ustidagi qo'shimcha tugmalar: [[(matn, data), ...], ...]."""
    keys = [[types.InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in rows]
    keys.append([types.InlineKeyboardButton(text="📱 Ilovani ochish", web_app=types.WebAppInfo(url=config.WEBAPP_URL))])
    return types.InlineKeyboardMarkup(inline_keyboard=keys)


async def send(uid, text, markup=None, **kwargs) -> bool:
    if not uid:
        return False
    try:
        await bot.send_message(uid, text, reply_markup=markup or open_app(), **kwargs)
        return True
    except TelegramAPIError as e:
        log.info("Xabar yetmadi: %s", type(e).__name__)
        return False


async def send_file(chat_id, file_id, file_type, caption=None):
    if file_type == "photo":
        await bot.send_photo(chat_id, file_id, caption=caption)
    elif file_type == "document":
        await bot.send_document(chat_id, file_id, caption=caption)


async def supers(text):
    for uid in config.SUPER_ADMINS:
        await send(uid, text)


class AlertHandler(logging.Handler):
    """ERROR yozuvlari haqida super adminga xabar beradi, ko'pi bilan 10 daqiqada bir marta."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.last = 0
        self.tasks = set()

    def emit(self, record):
        if time.monotonic() - self.last < 600:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self.last = time.monotonic()
        text = record.getMessage().replace(config.TOKEN, "***")[:300]
        task = loop.create_task(supers(f"⚠️ Serverda xatolik ({record.name}):\n{text}\n\nTafsilotlar server jurnalida."))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
