import html
import os

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.repositories.business_user import BusinessUserRepository
from app.utils.i18n import Translator

router = Router(name="help")


async def send_help(message: Message, session: AsyncSession, tg_id: int, t: Translator) -> None:
    admins = await BusinessUserRepository(session).businesses_for_user(tg_id)
    superadmin = tg_id in get_settings().superadmin_ids
    text = t("help_customer")
    if admins:
        text += "\n\n" + t("help_admin")
    if superadmin:
        text += "\n\n" + t("help_superadmin")
    text = html.escape(text).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")
    username = (get_settings().support_username or "").strip().lstrip("@")
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t("support_button"), url=f"https://t.me/{html.escape(username)}")]]) if username else None
    await message.answer(text, parse_mode="HTML", reply_markup=markup)


@router.message(Command("help"))
async def help_command(message: Message, session: AsyncSession, t: Translator) -> None:
    await send_help(message, session, message.from_user.id, t)
