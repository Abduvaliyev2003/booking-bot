import logging

from aiogram import Bot, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types.error_event import ErrorEvent
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.keyboards import language_keyboard, phone_keyboard
from app.services.booking import BookingService
from app.states.flows import RegisterFlow

router = Router(name="start")
logger = logging.getLogger(__name__)


@router.message(CommandStart())
async def start(message: Message, command: CommandObject, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    slug = command.args
    if not slug:
        await message.answer(tr["register_hint"])
        return
    business = await BookingService(session).business_by_slug(slug)
    if business is None:
        await message.answer(tr["business_missing"])
        return
    await state.clear()
    await state.update_data(business_id=business.id, slug=slug)
    await message.answer(tr["welcome"], reply_markup=language_keyboard())


@router.callback_query(lambda c: c.data and c.data.startswith("lang:"))
async def choose_language(callback: CallbackQuery, state: FSMContext, tr: dict) -> None:
    lang = callback.data.split(":", 1)[1]
    if lang not in {"uz", "ru"}:
        await callback.answer(tr["selection_invalid"], show_alert=True)
        return
    await state.update_data(language=lang)
    await callback.message.answer(tr["language_saved"])
    await callback.message.answer(tr["share_phone"], reply_markup=phone_keyboard(tr["share_phone"]))
    await callback.answer()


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
        await message.answer(kwargs.get("tr", {}).get("error", "Xatolik yuz berdi."))
    return True
