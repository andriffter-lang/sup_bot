# --- SUP RENT BOT ---
# Telegram bot for SUP board rental with admin panel & reminders
import asyncio
import os
import sqlite3
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))
PRICE = int(os.getenv("PRICE_PER_HOUR"))
MAX_SUPS = int(os.getenv("MAX_SUPS"))
LOCATION_NAME = os.getenv("LOCATION_NAME")
CARD_INFO = os.getenv("CARD_INFO")

bot = Bot(token=TOKEN)
dp = Dispatcher()
scheduler = AsyncIOScheduler()

conn = sqlite3.connect("database.db")
c = conn.cursor()
c.execute("""CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    name TEXT,
    date TEXT,
    start_time TEXT,
    end_time TEXT,
    sups INTEGER,
    total INTEGER,
    paid INTEGER DEFAULT 0
)""")
conn.commit()

def get_free_sups(date, time):
    c.execute("SELECT SUM(sups) FROM bookings WHERE date=? AND start_time<=? AND end_time>?", (date, time, time))
    booked = c.fetchone()[0]
    return MAX_SUPS - (booked or 0)

@dp.message(Command("start"))
async def start_cmd(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📅 Забронировать", callback_data="book")]])
    await message.answer("🏄 Прокат SUP досок\nВыберите действие:", reply_markup=kb)

@dp.callback_query(lambda c: c.data == "book")
async def booking_step1(callback: types.CallbackQuery):
    today = datetime.now()
    kb = InlineKeyboardMarkup()
    for i in range(5):
        day = today + timedelta(days=i)
        kb.add(InlineKeyboardButton(text=day.strftime("%d.%m.%Y"), callback_data=f"date:{day.strftime('%Y-%m-%d')}"))
    await callback.message.edit_text("📅 Выберите дату:", reply_markup=kb)

@dp.callback_query(lambda c: c.data.startswith("date:"))
async def booking_step2(callback: types.CallbackQuery):
    date = callback.data.split(":")[1]
    kb = InlineKeyboardMarkup()
    for h in range(10, 20):
        kb.add(InlineKeyboardButton(text=f"{h}:00", callback_data=f"time:{date}:{h}"))
    await callback.message.edit_text(f"🕓 Дата: {date}\nВыберите время начала:", reply_markup=kb)

@dp.callback_query(lambda c: c.data.startswith("time:"))
async def booking_step3(callback: types.CallbackQuery):
    _, date, hour = callback.data.split(":")
    hour = int(hour)
    kb = InlineKeyboardMarkup()
    for dur in range(1, 5):
        kb.add(InlineKeyboardButton(text=f"{dur} ч.", callback_data=f"dur:{date}:{hour}:{dur}"))
    await callback.message.edit_text(f"📅 {date}\n🕒 {hour}:00\n⏳ Выберите продолжительность:", reply_markup=kb)

@dp.callback_query(lambda c: c.data.startswith("dur:"))
async def booking_step4(callback: types.CallbackQuery):
    _, date, hour, dur = callback.data.split(":")
    hour, dur = int(hour), int(dur)
    kb = InlineKeyboardMarkup()
    for n in range(1, MAX_SUPS+1):
        if n <= get_free_sups(date, f"{hour:02d}:00"):
            kb.add(InlineKeyboardButton(text=f"{n}", callback_data=f"confirm:{date}:{hour}:{dur}:{n}"))
    await callback.message.edit_text(f"⏳ {dur} ч.\n🛶 Выберите количество сапов:", reply_markup=kb)

@dp.callback_query(lambda c: c.data.startswith("confirm:"))
async def booking_confirm(callback: types.CallbackQuery):
    _, date, hour, dur, sups = callback.data.split(":")
    hour, dur, sups = int(hour), int(dur), int(sups)
    end_hour = hour + dur
    total = sups * dur * PRICE
    c.execute("INSERT INTO bookings (user_id,name,date,start_time,end_time,sups,total) VALUES (?,?,?,?,?,?,?)",
              (callback.from_user.id, callback.from_user.full_name, date, f"{hour:02d}:00", f"{end_hour:02d}:00", sups, total))
    conn.commit()
    text = (f"✅ Бронирование подтверждено\n\n📅 {date}\n🕒 {hour}:00 - {end_hour}:00\n"
            f"🛶 {sups} сап(ов)\n💰 {total} ₽\n📍 {LOCATION_NAME}\n\n💳 Оплата: {CARD_INFO}")
    await callback.message.edit_text(text)
    await bot.send_message(ADMIN_ID, f"📢 Новая бронь:\n{callback.from_user.full_name}\n{date} {hour}:00 - {end_hour}:00\n🛶 {sups} | 💰 {total} ₽")
    remind_time = datetime.strptime(f"{date} {hour:02d}:00", "%Y-%m-%d %H:%M") - timedelta(hours=1)
    scheduler.add_job(send_reminder, "date", run_date=remind_time, args=[callback.from_user.id, date, hour, end_hour, sups, total])

async def send_reminder(uid, date, hour, end_hour, sups, total):
    await bot.send_message(uid, f"⏰ Напоминание:\n📅 {date}\n🕒 {hour}:00 - {end_hour}:00\n🛶 {sups} сап(ов)\n💰 {total} ₽\n📍 {LOCATION_NAME}")

@dp.message(Command("admin"))
async def admin_panel(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    today = datetime.now().strftime("%Y-%m-%d")
    c.execute("SELECT name,date,start_time,end_time,sups,total,paid,id FROM bookings WHERE date=?", (today,))
    rows = c.fetchall()
    if not rows:
        await message.answer("📭 На сегодня нет броней")
        return
    txt = "📅 Брони на сегодня:\n\n"
    for r in rows:
        status = "✅" if r[6] else "❌"
        txt += f"{r[0]} — {r[2]}-{r[3]} | {r[4]} сап | {r[5]} ₽ {status}\n"
    await message.answer(txt)

async def main():
    scheduler.start()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
