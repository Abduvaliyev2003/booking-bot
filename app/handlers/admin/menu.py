import asyncio
import logging

from aiogram import Bot, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, Message
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.keyboards.admin import admin_menu_keyboard
from app.utils.i18n import Translator
from app.config import get_settings
from app.repositories.business_user import BusinessUserRepository
from app.utils.commands import set_user_commands
from app.utils.qr import make_qr_png

logger = logging.getLogger(__name__)

router = Router(name="admin_menu")


@router.message(LocalizedText("admin_open"), IsBusinessAdmin())
async def open_menu(message: Message, t: Translator) -> None:
    await message.answer(t("admin_menu_title"), reply_markup=admin_menu_keyboard(t))


@router.message(Command("admin"))
async def open_admin_command(message: Message, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    selected = business
    if selected is None:
        businesses = await BusinessUserRepository(session).businesses_for_user(message.from_user.id)
        selected = businesses[0] if businesses else None
    if selected is None or (
        selected.owner_tg_id != message.from_user.id
        and await BusinessUserRepository(session).role_for(selected.id, message.from_user.id) not in {"owner", "admin"}
    ):
        await message.answer(t("admin_forbidden"))
        return
    await state.update_data(business_id=selected.id, business_slug=selected.slug)
    await set_user_commands(message.bot, message.from_user.id, admin=True)
    await message.answer(t("admin_menu_title"), reply_markup=admin_menu_keyboard(t))


@router.message(LocalizedText("admin_customer_link"), IsBusinessAdmin())
async def customer_link(message: Message, business: Business, bot: Bot, t: Translator) -> None:
    await send_link(message, business, bot, t)


async def send_link(message: Message, business: Business, bot: Bot, t: Translator) -> None:
    settings = get_settings()
    username = (settings.bot_username or "").strip().lstrip("@")
    if not username:
        try:
            username = (await bot.get_me()).username or ""
        except Exception:
            logger.exception("Could not resolve Telegram bot username", extra={"business_id": business.id})
            await message.answer(t("link_unavailable"))
            return
    if not username:
        await message.answer(t("link_unavailable"))
        return
    link = f"https://t.me/{username}/{settings.miniapp_name}?startapp={business.slug}" if settings.miniapp_name else f"https://t.me/{username}?start={business.slug}"
    await message.answer(t("admin_customer_link_text", link=link))
    try:
        png = await asyncio.to_thread(make_qr_png, link)
        await message.answer_photo(BufferedInputFile(png, filename="booking-link.png"), caption=t("link_qr_caption"))
    except Exception:
        logger.exception("Could not create company booking QR", extra={"business_id": business.id})
        await message.answer(t("link_qr_failed"))


@router.message(Command("link"))
async def link_command(message: Message, session: AsyncSession, state: FSMContext, business: Business | None, t: Translator) -> None:
    selected = business
    authorized = False
    if selected is not None:
        authorized = selected.owner_tg_id == message.from_user.id or await BusinessUserRepository(session).role_for(selected.id, message.from_user.id) in {"owner", "admin"}
    if not authorized:
        selected = None
    if selected is None:
        businesses = await BusinessUserRepository(session).businesses_for_user(message.from_user.id)
        selected = businesses[0] if businesses else None
    if selected is None:
        await message.answer(t("admin_forbidden"))
        return
    await state.update_data(business_id=selected.id, business_slug=selected.slug)
    await send_link(message, selected, message.bot, t)
