from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from app.db.models import Business
from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.keyboards.admin import admin_menu_keyboard
from app.utils.i18n import Translator

router = Router(name="admin_menu")


@router.message(Command("admin"), IsBusinessAdmin())
@router.message(LocalizedText("admin_open"), IsBusinessAdmin())
async def open_menu(message: Message, t: Translator) -> None:
    await message.answer(t("admin_menu_title"), reply_markup=admin_menu_keyboard(t))


@router.message(LocalizedText("admin_today"), IsBusinessAdmin())
async def today_soon(message: Message, t: Translator) -> None:
    await message.answer(t("admin_coming_soon"))


@router.message(LocalizedText("admin_customer_link"), IsBusinessAdmin())
async def customer_link(message: Message, business: Business, bot, t: Translator) -> None:
    me = await bot.get_me()
    await message.answer(t("admin_customer_link_text", link=f"https://t.me/{me.username}?start={business.slug}"))
