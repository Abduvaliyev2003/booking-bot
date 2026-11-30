import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart, Filter
from aiogram.types.error_event import ErrorEvent
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.keyboards.inline import language_keyboard
from app.keyboards.reply import contact_keyboard, main_menu_keyboard
from app.services.booking import BookingService
from app.services.start import StartService
from app.states.flows import RegisterFlow
from app.utils.i18n import Translator, translator, translate

router = Router(name="start")
logger = logging.getLogger(__name__)


class MainMenuActionFilter(Filter):
    async def __call__(self, message: Message, t: Translator) -> bool:
        return message.text in {t("menu_book"), t("menu_bookings"), t("menu_language")}


@router.message(CommandStart())
async def start(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    session: AsyncSession,
    business: Business | None,
    t: Translator,
) -> None:
    slug = command.args
    if not slug:
        await state.clear()
        await message.answer(t("start_link"))
        return
    if business is None:
        await state.clear()
        await message.answer(t("business_missing"))
        return
    await state.update_data(business_id=business.id, business_slug=business.slug)
    service = StartService(session)
    customer = await service.customer(business.id, message.from_user.id)
    if customer is None:
        await message.answer(t("choose_language"), reply_markup=language_keyboard(t))
        return
    await state.update_data(language=customer.language)
    await message.answer(t("greeting", business=business.name), reply_markup=main_menu_keyboard(t))


@router.callback_query(lambda c: c.data and c.data.startswith("lang:"))
async def choose_language(callback: CallbackQuery, state: FSMContext, business: Business | None, t: Translator) -> None:
    lang = callback.data.split(":", 1)[1]
    if lang not in {"uz", "ru"}:
        await callback.answer(t("selection_invalid"), show_alert=True)
        return
    if business is None:
        await callback.answer(t("business_missing"), show_alert=True)
        return
    await state.update_data(language=lang)
    selected_t = translator(lang)
    await callback.message.answer(selected_t("language_saved"))
    await callback.message.answer(selected_t("contact_prompt"), reply_markup=contact_keyboard(selected_t))
    await callback.answer()


@router.message(F.contact)
async def save_customer_contact(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    business: Business | None,
    t: Translator,
) -> None:
    data = await state.get_data()
    if business is None or not data.get("language"):
        await message.answer(t("start_link"))
        return
    if message.contact.user_id != message.from_user.id:
        await message.answer(t("phone_required"))
        return
    await StartService(session).save_customer_contact(
        business_id=business.id,
        tg_id=message.from_user.id,
        name=message.from_user.full_name,
        phone=message.contact.phone_number,
        language=data["language"],
    )
    await state.update_data(language=data["language"])
    await message.answer(t("customer_saved"))
    await message.answer(t("greeting", business=business.name), reply_markup=main_menu_keyboard(t))


@router.message(MainMenuActionFilter())
async def menu_coming_soon(message: Message, t: Translator) -> None:
    await message.answer(t("coming_soon"))


@router.message(Command("register"))
async def register(message: Message, state: FSMContext, tr: dict) -> None:
    await state.clear()
    await state.set_state(RegisterFlow.name)
    await message.answer(tr["register_name"])


@router.message(RegisterFlow.name)
async def register_name(message: Message, state: FSMContext, tr: dict) -> None:
    name = (message.text or "").strip()
    if not name:
        await message.answer(tr["register_name"])
        return
    await state.update_data(reg_name=name)
    await state.set_state(RegisterFlow.phone)
    await message.answer(tr["register_phone"])


@router.message(RegisterFlow.phone)
async def register_phone(message: Message, state: FSMContext, tr: dict) -> None:
    phone = (message.text or "").strip()
    if not phone:
        await message.answer(tr["register_phone"])
        return
    await state.update_data(reg_phone=phone)
    await state.set_state(RegisterFlow.timezone)
    await message.answer(tr["register_timezone"])


@router.message(RegisterFlow.timezone)
async def register_timezone(message: Message, state: FSMContext, session: AsyncSession, tr: dict, bot: Bot) -> None:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    tz = (message.text or "").strip()
    try:
        ZoneInfo(tz)
    except ZoneInfoNotFoundError:
        await message.answer(tr["register_timezone"])
        return
    data = await state.get_data()
    business = await BookingService(session).register_business(owner_tg_id=message.from_user.id, name=data["reg_name"], phone=data["reg_phone"], timezone_name=tz)
    await state.clear()
    bot_info = await bot.get_me()
    await message.answer(tr["registered"].format(link=f"https://t.me/{bot_info.username}?start={business.slug}"))


@router.errors()
async def error_handler(event: ErrorEvent, exception: Exception, **kwargs):
    logger.exception("Unhandled update error", exc_info=exception)
    update = event.update
    message = update.message or (update.callback_query.message if update.callback_query else None)
    if message:
        await message.answer(translate(kwargs.get("lang", "uz"), "error"))
    return True
