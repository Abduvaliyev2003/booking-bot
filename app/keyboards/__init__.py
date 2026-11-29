from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def language_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="O'zbekcha", callback_data="lang:uz")
    builder.button(text="Русский", callback_data="lang:ru")
    return builder.as_markup()


def phone_keyboard(text: str):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=text, request_contact=True)]], resize_keyboard=True, one_time_keyboard=True)


def customer_menu_keyboard(my_bookings: str):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=my_bookings)]], resize_keyboard=True)


def options_keyboard(items, prefix: str):
    builder = InlineKeyboardBuilder()
    for item in items:
        builder.button(text=item[1], callback_data=f"{prefix}:{item[0]}")
    builder.adjust(1)
    return builder.as_markup()


def dates_keyboard(start: date, count: int = 14):
    builder = InlineKeyboardBuilder()
    for offset in range(count):
        day = start.fromordinal(start.toordinal() + offset)
        builder.button(text=day.strftime("%d.%m"), callback_data=f"date:{day.isoformat()}")
    builder.adjust(4)
    return builder.as_markup()


def slots_keyboard(slots: list[datetime]):
    builder = InlineKeyboardBuilder()
    for slot in slots:
        builder.button(text=slot.strftime("%H:%M"), callback_data=f"slot:{slot.isoformat(timespec='minutes')}")
    builder.adjust(3)
    return builder.as_markup()


def bookings_keyboard(bookings, timezone_name: str = "UTC"):
    builder = InlineKeyboardBuilder()
    for booking in bookings:
        local = booking.start_at.astimezone(ZoneInfo(timezone_name))
        builder.button(text=f"#{booking.id} · {local:%d.%m %H:%M} · Bekor qilish", callback_data=f"cancel:{booking.id}")
    builder.adjust(1)
    return builder.as_markup()
