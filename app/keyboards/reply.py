from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from app.utils.i18n import Translator


def contact_keyboard(t: Translator) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t("share_phone"), request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def main_menu_keyboard(t: Translator) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t("menu_book")), KeyboardButton(text=t("menu_bookings"))],
            [KeyboardButton(text=t("menu_language"))],
        ],
        resize_keyboard=True,
    )
