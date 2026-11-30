from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.utils.i18n import Translator


def language_keyboard(t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=t("language_uz"), callback_data="lang:uz")
    builder.button(text=t("language_ru"), callback_data="lang:ru")
    builder.adjust(2)
    return builder.as_markup()
