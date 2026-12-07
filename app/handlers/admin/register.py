import logging
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.keyboards.admin import RegisterConfirmCallback, RegisterTimezoneCallback, registration_confirmation_keyboard, timezone_keyboard
from app.keyboards.reply import contact_keyboard
from app.repositories.business_user import BusinessUserRepository
from app.services.business import BusinessService, FreePlanUnavailableError, OwnerAlreadyRegisteredError
from app.states.admin import RegisterBusinessFlow
from app.utils.i18n import Translator, translator
from app.config import get_settings
from app.utils.phone import normalize_uzbek_phone
from app.utils.commands import set_user_commands

router = Router(name="admin_register")
logger = logging.getLogger(__name__)


@router.message(Command("register"))
async def begin(message: Message, state: FSMContext, session: AsyncSession, t: Translator) -> None:
    if await BusinessUserRepository(session).owner_has_business(message.from_user.id):
        await message.answer(t("admin_owner_exists"))
        return
    await state.clear()
    await state.set_state(RegisterBusinessFlow.name)
    await message.answer(t("admin_register_name"))


@router.message(RegisterBusinessFlow.name)
async def name(message: Message, state: FSMContext, t: Translator) -> None:
    value = (message.text or "").strip()
    if not value or len(value) > 200:
        await message.answer(t("admin_register_name_invalid"))
        return
    await state.update_data(reg_name=value)
    await state.set_state(RegisterBusinessFlow.phone)
    await message.answer(t("admin_register_phone"), reply_markup=contact_keyboard(t))


@router.message(RegisterBusinessFlow.phone, F.contact)
async def phone_contact(message: Message, state: FSMContext, t: Translator) -> None:
    if message.contact.user_id != message.from_user.id:
        await message.answer(t("admin_register_phone_invalid"))
        return
    await _save_phone(message, state, message.contact.phone_number, t)


@router.message(RegisterBusinessFlow.phone, F.text)
async def phone_text(message: Message, state: FSMContext, t: Translator) -> None:
    value = (message.text or "").strip()
    if not re.fullmatch(r"[+\d()\-\s]{7,32}", value):
        await message.answer(t("admin_register_phone_invalid"))
        return
    await _save_phone(message, state, value, t)


async def _save_phone(message: Message, state: FSMContext, phone: str, t: Translator) -> None:
    try:
        normalized = normalize_uzbek_phone(phone)
    except ValueError:
        await message.answer(t("admin_register_phone_invalid"))
        return
    await state.update_data(reg_phone=normalized)
    await state.set_state(RegisterBusinessFlow.confirm)
    await message.answer(t("admin_register_timezone_prompt"), reply_markup=timezone_keyboard(t))


@router.callback_query(RegisterTimezoneCallback.filter(), RegisterBusinessFlow.confirm)
async def timezone_choice(callback: CallbackQuery, callback_data: RegisterTimezoneCallback, state: FSMContext, t: Translator) -> None:
    if callback_data.action == "default":
        await _show_confirmation(callback, state, "Asia/Tashkent", t)
    elif callback_data.action == "other":
        await state.set_state(RegisterBusinessFlow.timezone_custom)
        await callback.message.answer(t("admin_register_timezone_custom"))
    else:
        await callback.answer(t("admin_invalid_selection"), show_alert=True)
        return
    await callback.answer()


@router.message(RegisterBusinessFlow.timezone_custom)
async def custom_timezone(message: Message, state: FSMContext, t: Translator) -> None:
    value = (message.text or "").strip()
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        await message.answer(t("admin_register_timezone_invalid"))
        return
    await state.set_state(RegisterBusinessFlow.confirm)
    data = await state.get_data()
    await state.update_data(reg_timezone=value)
    await message.answer(t("admin_register_confirm_text", name=data["reg_name"], phone=data["reg_phone"], timezone=value), reply_markup=registration_confirmation_keyboard(t))


async def _show_confirmation(callback: CallbackQuery, state: FSMContext, timezone: str, t: Translator) -> None:
    data = await state.get_data()
    await state.update_data(reg_timezone=timezone)
    await callback.message.answer(t("admin_register_confirm_text", name=data["reg_name"], phone=data["reg_phone"], timezone=timezone), reply_markup=registration_confirmation_keyboard(t))


@router.callback_query(RegisterConfirmCallback.filter(), RegisterBusinessFlow.confirm)
async def confirm(callback: CallbackQuery, callback_data: RegisterConfirmCallback, state: FSMContext, session: AsyncSession, bot, t: Translator) -> None:
    if callback_data.action == "cancel":
        await state.clear()
        await callback.message.answer(t("admin_register_cancelled"))
        await callback.answer()
        return
    if callback_data.action != "confirm":
        await callback.answer(t("admin_invalid_selection"), show_alert=True)
        return
    data = await state.get_data()
    try:
        business = await BusinessService(session).register_business(
            owner_tg_id=callback.from_user.id,
            name=data["reg_name"], phone=data["reg_phone"], timezone_name=data["reg_timezone"],
        )
        await session.commit()
    except OwnerAlreadyRegisteredError:
        await state.clear()
        await callback.message.answer(t("admin_owner_exists"))
        await callback.answer()
        return
    except FreePlanUnavailableError:
        await callback.message.answer(t("admin_free_plan_missing"))
        await callback.answer()
        return
    except Exception:
        logger.exception("Business registration failed", extra={"owner_tg_id": callback.from_user.id})
        await callback.message.answer(t("error"))
        await callback.answer()
        return
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start={business.slug}"
    await state.clear()
    await state.update_data(business_id=business.id, business_slug=business.slug, language=data.get("language", "uz"))
    await set_user_commands(bot, callback.from_user.id, admin=True)
    await callback.message.answer(t("admin_register_done", link=link))
    for admin_id in get_settings().superadmin_ids:
        try:
            await bot.send_message(admin_id, t("sa_new_business", name=business.name, slug=business.slug, owner=business.owner_tg_id))
        except Exception:
            logger.exception("Could not notify superadmin about new business", extra={"business_id": business.id, "superadmin_id": admin_id})
    await callback.answer()
