import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.keyboards.customer import (
    BookingCallback, BookingDateCallback, BookingSlotCallback, confirmation_keyboard,
    dates_picker, service_picker, slots_picker, staff_picker,
)
from app.keyboards.reply import contact_keyboard
from app.services.booking import BookingConflictError, BookingLimitReachedError, BookingService
from app.keyboards.billing import upgrade_keyboard
from app.states.booking import BookingFlow
from app.utils.i18n import Translator
from app.services.start import StartService

router = Router(name="customer_booking_flow")
logger = logging.getLogger(__name__)


async def _show_services(message: Message, service: BookingService, business_id: int, t: Translator) -> None:
    items = await service.list_services(business_id)
    if not items:
        await message.answer(t("no_services"))
        return
    await message.answer(t("choose_service"), reply_markup=service_picker(items, t, back=True))


async def _show_dates(message: Message, state: FSMContext, service: BookingService, business: Business, t: Translator) -> None:
    data = await state.get_data()
    zone = ZoneInfo(business.timezone)
    today = datetime.now(zone).date()
    chosen_staff = int(data.get("staff_id", 0)) or None
    available: list[date] = []
    for offset in range(14):
        day = today + timedelta(days=offset)
        slots = await service.available_slots(business.id, int(data["service_id"]), day, staff_id=chosen_staff)
        if slots:
            available.append(day)
    await state.set_state(BookingFlow.day)
    if not available:
        await message.answer(t("no_slots_suggest_date"), reply_markup=service_picker(await service.list_services(business.id), t, back=True))
        return
    await message.answer(t("choose_date"), reply_markup=dates_picker(available, t, back_action="back_staff"))


@router.message(F.text, lambda message, t: message.text == t("menu_book"))
@router.message(Command("book"))
async def begin_booking(message: Message, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if business is None:
        businesses = await StartService(session).businesses_for_customer(message.from_user.id)
        if not businesses:
            await message.answer(t("start_link_hint")); return
        buttons = [[InlineKeyboardButton(text=row[0].name, callback_data=f"bookbiz:{row[0].slug}")] for row in businesses]
        await message.answer(t("choose_business_for_booking"), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
        return
    await start_booking_for_business(message, state, session, business, t, message.from_user.id)


async def start_booking_for_business(message: Message, state: FSMContext, session: AsyncSession, business: Business, t: Translator, tg_id: int) -> None:
    service = BookingService(session)
    customer = await service.get_customer(business.id, tg_id)
    if customer is None:
        await message.answer(t("contact_prompt"), reply_markup=contact_keyboard(t)); return
    await state.update_data(business_id=business.id, business_slug=business.slug, service_id=None, staff_id=0)
    await state.set_state(BookingFlow.service)
    await _show_services(message, service, business.id, t)


@router.callback_query(F.data.startswith("bookbiz:"))
async def choose_business_for_booking(callback: CallbackQuery, state: FSMContext, session: AsyncSession, t: Translator) -> None:
    slug = callback.data.split(":", 1)[1]
    business = await StartService(session).business_by_slug(slug)
    if business is None:
        await callback.answer(t("business_missing"), show_alert=True)
        return
    await state.clear()
    await state.update_data(business_id=business.id, business_slug=business.slug)
    await start_booking_for_business(callback.message, state, session, business, t, callback.from_user.id)
    await callback.answer()


@router.callback_query(BookingCallback.filter(F.action == "back_menu"), BookingFlow.service)
async def back_to_menu(callback: CallbackQuery, state: FSMContext, business: Business | None, t: Translator) -> None:
    await state.clear()
    if business:
        await state.update_data(business_id=business.id, business_slug=business.slug)
    await callback.message.answer(t("booking_cancelled"))
    await callback.answer()


@router.callback_query(BookingCallback.filter(F.action == "service"), BookingFlow.service)
async def choose_service(callback: CallbackQuery, callback_data: BookingCallback, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if business is None:
        await callback.answer(t("business_missing"), show_alert=True); return
    service = BookingService(session)
    selected = await service.service(business.id, callback_data.item_id)
    if selected is None:
        await callback.answer(t("selection_invalid"), show_alert=True); return
    staff = await service.list_staff(business.id, callback_data.item_id)
    if not staff:
        await callback.message.answer(t("no_staff"))
        await callback.answer()
        return
    await state.update_data(service_id=selected.id, service_name=selected.name, service_price=str(selected.price), service_duration=selected.duration_min)
    if len(staff) == 1:
        await state.update_data(staff_id=staff[0].id, staff_name=staff[0].name, staff_choice=False)
        await _show_dates(callback.message, state, service, business, t)
    else:
        await state.update_data(staff_choice=True)
        await state.set_state(BookingFlow.staff)
        await callback.message.answer(t("choose_staff"), reply_markup=staff_picker(staff, t))
    await callback.answer()


@router.callback_query(BookingCallback.filter(F.action == "staff"), BookingFlow.staff)
async def choose_staff(callback: CallbackQuery, callback_data: BookingCallback, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if business is None:
        await callback.answer(t("business_missing"), show_alert=True); return
    service = BookingService(session)
    data = await state.get_data()
    if callback_data.item_id == 0:
        await state.update_data(staff_id=0, staff_name=t("booking_any_staff"))
    else:
        member = await service.staff(business.id, callback_data.item_id, int(data["service_id"]))
        if member is None:
            await callback.answer(t("selection_invalid"), show_alert=True); return
        await state.update_data(staff_id=member.id, staff_name=member.name)
    await _show_dates(callback.message, state, service, business, t)
    await callback.answer()


@router.callback_query(BookingDateCallback.filter(), BookingFlow.day)
async def choose_date(callback: CallbackQuery, callback_data: BookingDateCallback, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if business is None:
        await callback.answer(t("business_missing"), show_alert=True); return
    try:
        day = date.fromisoformat(callback_data.day)
    except ValueError:
        await callback.answer(t("date_invalid"), show_alert=True); return
    today = datetime.now(ZoneInfo(business.timezone)).date()
    if not today <= day < today + timedelta(days=14):
        await callback.answer(t("date_expired"), show_alert=True); return
    data = await state.get_data()
    slots = await BookingService(session).available_slots(
        business.id, int(data["service_id"]), day, staff_id=int(data.get("staff_id", 0)) or None,
    )
    if not slots:
        await callback.message.answer(t("no_slots_suggest_date"))
        await _show_dates(callback.message, state, BookingService(session), business, t)
        await callback.answer(); return
    await state.update_data(day=day.isoformat())
    await state.set_state(BookingFlow.slot)
    await callback.message.answer(t("choose_time"), reply_markup=slots_picker(slots, business.timezone, t))
    await callback.answer()


@router.callback_query(BookingSlotCallback.filter(), BookingFlow.slot)
async def choose_slot(callback: CallbackQuery, callback_data: BookingSlotCallback, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if business is None:
        await callback.answer(t("business_missing"), show_alert=True); return
    data = await state.get_data()
    start_at = datetime.fromtimestamp(callback_data.start_ts, tz=timezone.utc)
    local = start_at.astimezone(ZoneInfo(business.timezone))
    if local.date().isoformat() != data.get("day"):
        await callback.answer(t("selection_invalid"), show_alert=True); return
    service = BookingService(session)
    options = await service.available_slots(
        business.id, int(data["service_id"]), local.date(), staff_id=int(data.get("staff_id", 0)) or None,
    )
    member = next((staff for instant, staff in options if instant == start_at and staff.id == callback_data.staff_id), None)
    if member is None:
        await callback.answer(t("slot_taken"), show_alert=True)
        await _show_dates(callback.message, state, service, business, t)
        return
    await state.update_data(slot_ts=callback_data.start_ts, chosen_staff_id=member.id, chosen_staff_name=member.name)
    await state.set_state(BookingFlow.confirm)
    await callback.message.answer(t(
        "booking_review", service=data["service_name"], staff=member.name,
        when=local.strftime("%d.%m.%Y %H:%M"), price=data["service_price"],
    ), reply_markup=confirmation_keyboard(t))
    await callback.answer()


@router.callback_query(BookingCallback.filter(F.action == "back_services"), BookingFlow.staff)
async def back_services(callback: CallbackQuery, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if not business:
        await callback.answer(t("business_missing"), show_alert=True); return
    await state.set_state(BookingFlow.service)
    await _show_services(callback.message, BookingService(session), business.id, t)
    await callback.answer()


@router.callback_query(BookingCallback.filter(F.action == "back_staff"), BookingFlow.day)
async def back_staff(callback: CallbackQuery, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if not business:
        await callback.answer(t("business_missing"), show_alert=True); return
    data = await state.get_data()
    if data.get("staff_choice"):
        members = await BookingService(session).list_staff(business.id, int(data["service_id"]))
        await state.set_state(BookingFlow.staff)
        await callback.message.answer(t("choose_staff"), reply_markup=staff_picker(members, t))
    else:
        await _show_services(callback.message, BookingService(session), business.id, t)
        await state.set_state(BookingFlow.service)
    await callback.answer()


@router.callback_query(BookingCallback.filter(F.action == "back_dates"), BookingFlow.slot)
async def back_dates(callback: CallbackQuery, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if not business:
        await callback.answer(t("business_missing"), show_alert=True); return
    await _show_dates(callback.message, state, BookingService(session), business, t)
    await callback.answer()


@router.callback_query(BookingCallback.filter(F.action == "back_slots"), BookingFlow.confirm)
async def back_slots(callback: CallbackQuery, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if not business:
        await callback.answer(t("business_missing"), show_alert=True); return
    data = await state.get_data()
    day = date.fromisoformat(data["day"])
    slots = await BookingService(session).available_slots(business.id, int(data["service_id"]), day, staff_id=int(data.get("staff_id", 0)) or None)
    await state.set_state(BookingFlow.slot)
    if slots:
        await callback.message.answer(t("choose_time"), reply_markup=slots_picker(slots, business.timezone, t))
    else:
        await callback.message.answer(t("no_slots_suggest_date"))
        await _show_dates(callback.message, state, BookingService(session), business, t)
    await callback.answer()


@router.callback_query(BookingCallback.filter(F.action == "cancel_flow"), BookingFlow.confirm)
async def cancel_flow(callback: CallbackQuery, state: FSMContext, business: Business | None, t: Translator) -> None:
    await state.clear()
    if business:
        await state.update_data(business_id=business.id, business_slug=business.slug)
    await callback.message.answer(t("booking_cancelled"))
    await callback.answer()


@router.callback_query(BookingCallback.filter(F.action == "confirm"), BookingFlow.confirm)
async def confirm_booking(callback: CallbackQuery, state: FSMContext, session: AsyncSession, business: Business | None, bot: Bot, t: Translator) -> None:
    if business is None:
        await callback.answer(t("business_missing"), show_alert=True); return
    data = await state.get_data()
    customer = await BookingService(session).get_customer(business.id, callback.from_user.id)
    if customer is None:
        await callback.answer(t("phone_required"), show_alert=True); return
    current_service = await BookingService(session).service(business.id, int(data["service_id"]))
    if current_service is None:
        await callback.answer(t("selection_invalid"), show_alert=True); return
    if current_service.price != Decimal(data["service_price"]) or current_service.duration_min != int(data["service_duration"]):
        await state.set_state(BookingFlow.service)
        await callback.message.answer(t("booking_service_changed"))
        await _show_services(callback.message, BookingService(session), business.id, t)
        await callback.answer()
        return
    start_at = datetime.fromtimestamp(int(data["slot_ts"]), tz=timezone.utc)
    service = BookingService(session)
    try:
        booking, member, item = await service.create_booking(
            business_id=business.id, customer_id=customer.id,
            service_id=int(data["service_id"]), start_at=start_at,
            staff_id=int(data["chosen_staff_id"]),
        )
        await session.commit()
    except BookingConflictError:
        await callback.message.answer(t("slot_taken"))
        await callback.answer()
        await _show_dates(callback.message, state, service, business, t)
        return
    except BookingLimitReachedError:
        await callback.message.answer(t("booking_limit_reached"))
        try:
            await bot.send_message(business.owner_tg_id, t("owner_booking_limit_notice"), reply_markup=upgrade_keyboard(t))
        except Exception:
            logger.exception("Failed to notify owner about booking quota", extra={"business_id": business.id})
        await callback.answer()
        return
    except Exception:
        logger.exception("Booking creation failed", extra={"business_id": business.id, "customer_id": customer.id})
        await session.rollback()
        await callback.message.answer(t("error"))
        await callback.answer()
        return
    local = booking.start_at.astimezone(ZoneInfo(business.timezone))
    await state.clear()
    await state.update_data(business_id=business.id, business_slug=business.slug, language=customer.language)
    await callback.message.answer(t("booking_done_detail", service=item.name, staff=member.name, when=local.strftime("%d.%m.%Y %H:%M"), price=booking.price))
    await service.notify_booking_created(bot, business, booking, customer, member, item)
    await callback.answer()


@router.callback_query(F.data.startswith("book:") | F.data.startswith("bday:") | F.data.startswith("bslot:"))
async def stale_booking_callback(callback: CallbackQuery, t: Translator) -> None:
    await callback.answer(t("selection_invalid"), show_alert=True)
