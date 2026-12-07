import logging

from aiogram import Bot
from aiogram.types import BotCommand, BotCommandScopeChat

from app.config import get_settings

logger = logging.getLogger(__name__)

_DESCRIPTIONS = {
    "uz": {
        "start": "Boshlang‘ich ekran", "book": "Navbat olish", "mybookings": "Mening navbatlarim",
        "language": "Tilni tanlash", "help": "Yordam", "admin": "Boshqaruv paneli",
        "today": "Bugungi navbatlar", "link": "Firma havolalari va QR kod",
        "sa_stats": "Umumiy statistika", "sa_businesses": "Firmalarni boshqarish", "sa_payments": "To‘lovlarni boshqarish",
    },
    "ru": {
        "start": "Главный экран", "book": "Записаться", "mybookings": "Мои записи",
        "language": "Выбрать язык", "help": "Помощь", "admin": "Панель управления",
        "today": "Записи на сегодня", "link": "Ссылки и QR-код компании",
        "sa_stats": "Общая статистика", "sa_businesses": "Управление компаниями", "sa_payments": "Управление платежами",
    },
}


def _commands(language: str, *, admin: bool = False, superadmin: bool = False) -> list[BotCommand]:
    names = ["start", "book", "mybookings", "language", "help"]
    if admin:
        names += ["admin", "today", "link"]
    if superadmin:
        names += ["sa_stats", "sa_businesses", "sa_payments"]
    return [BotCommand(command=name, description=_DESCRIPTIONS[language][name]) for name in names]


async def set_user_commands(bot: Bot, tg_id: int, *, admin: bool = True, superadmin: bool = False) -> None:
    """Update a chat's command menu; Telegram/API errors must not stop a flow."""
    superadmin = superadmin or tg_id in get_settings().superadmin_ids
    for language in ("uz", "ru"):
        try:
            await bot.set_my_commands(
                _commands(language, admin=admin, superadmin=superadmin),
                scope=BotCommandScopeChat(chat_id=tg_id), language_code=language,
            )
        except Exception:
            logger.exception("Could not update Telegram command menu", extra={"telegram_id": tg_id, "language": language})


async def set_startup_commands(bot: Bot) -> None:
    for language in ("uz", "ru"):
        try:
            await bot.set_my_commands(_commands(language), language_code=language)
        except Exception:
            logger.exception("Could not set default Telegram command menu", extra={"language": language})
    for tg_id in get_settings().superadmin_ids:
        await set_user_commands(bot, tg_id, admin=True, superadmin=True)
