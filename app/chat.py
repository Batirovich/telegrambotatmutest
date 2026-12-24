"""Bot chati: faqat kirish nuqtasi, telefon tasdig'i va bildirishnomalarga javob. Qolgan hammasi ilovada."""
import re

from aiogram import Dispatcher, F, types
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandStart

from . import applications, conversations, limits, notify, people, students
from .students import UserError

dp = Dispatcher()
dp.message.filter(F.chat.type == "private")
THREAD = re.compile(r"#T(\d+)")


@dp.message(CommandStart())
async def start(message: types.Message):
    await people.upsert_user(message.from_user)
    await message.answer(
        "Assalomu alaykum! Axborot texnologiyalari va menejment universiteti portaliga xush kelibsiz.",
        reply_markup=types.ReplyKeyboardRemove())
    await message.answer("Barcha xizmatlar ilova ichida. Bu chatga faqat bildirishnomalar keladi.",
                         reply_markup=notify.open_app())


@dp.message(F.contact)
async def contact(message: types.Message):
    # Boshqa odamning kontaktini yuborib, uning nomidan ro'yxatdan o'tib bo'lmaydi
    if message.contact.user_id != message.from_user.id:
        return await message.answer("❗ Faqat o'zingizning raqamingizni ulashing.")
    await people.upsert_user(message.from_user)
    await students.save_phone(message.from_user.id, message.contact.phone_number)
    await message.answer("✅ Raqamingiz tasdiqlandi. Ilovada davom eting.", reply_markup=types.ReplyKeyboardRemove())


@dp.message(F.text, F.reply_to_message.text.regexp(THREAD, mode="search"))
async def thread_reply(message: types.Message):
    acc = await people.access(message.from_user.id)
    text = message.text.strip()
    if not acc.registered or not text or len(text) > 3500 or not limits.allow("message", acc.uid):
        return await message.answer("❗ Xabar yuborilmadi. 3500 belgigacha matn yozing yoki biroz kuting.")
    try:
        await conversations.post(acc, int(THREAD.search(message.reply_to_message.text).group(1)), text)
        await message.answer("✅ Yuborildi.")
    except UserError as e:
        await message.answer(f"❗ {e}")


@dp.message()
async def anything_else(message: types.Message):
    await message.answer("Davom etish uchun ilovani oching.", reply_markup=notify.open_app())


async def drop_buttons(call: types.CallbackQuery):
    if isinstance(call.message, types.Message):
        try:
            await call.message.edit_reply_markup(reply_markup=notify.open_app())
        except TelegramAPIError:
            pass


@dp.callback_query(F.data.regexp(r"^qrep:\d+:\w+$"))
async def quick_reply(call: types.CallbackQuery):
    _, app_id, key = call.data.split(":")
    try:
        await applications.quick_reply(await people.access(call.from_user.id), int(app_id), key)
    except UserError as e:
        return await call.answer(str(e), show_alert=True)
    await call.answer("Javob yuborildi!")
    await drop_buttons(call)


@dp.callback_query(F.data.regexp(r"^cls_\d+$"))
async def close_thread(call: types.CallbackQuery):
    try:
        await conversations.close(call.from_user.id, int(call.data[4:]))
    except UserError as e:
        return await call.answer(str(e), show_alert=True)
    await call.answer("Yopildi")
    await drop_buttons(call)


@dp.callback_query()
async def old_button(call: types.CallbackQuery):
    await call.answer("Bu tugma eskirgan. Ilovani oching.", show_alert=True)
