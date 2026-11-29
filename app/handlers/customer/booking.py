import logging
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.keyboards import bookings_keyboard, customer_menu_keyboard, dates_keyboard, options_keyboard, slots_keyboard
from app.services.booking import BookingService

router = Router(name="customer")
logger = logging.getLogger(__name__)


async def tenant_context(state: FSMContext, repo: BookingService):
    data = await state.get_data()
    business_id = data.get("business_id")
    if not business_id:
        return None, data
    return await repo.business_by_id(int(business_id)), data


@router.message(F.contact)
async def contact_received(message: Message, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    data = await state.get_data()
    business_id = data.get("business_id")
    if not business_id:
        await message.answer(tr["start_link_hint"])
        return
    if message.contact.user_id not in (None, message.from_user.id):
        await message.answer(tr["phone_required"])
        return
    repo = BookingService(session)
    await repo.save_customer(int(business_id), message.from_user.id, message.from_user.full_name, message.contact.phone_number, data.get("language", "uz"))
    services = await repo.list_services(int(business_id))
    if not services:
        await message.answer(tr["no_services"])
        return
    await message.answer(tr["my_bookings"], reply_markup=customer_menu_keyboard(tr["my_bookings"]))
    await message.answer(tr["choose_service"], reply_markup=options_keyboard([(s.id, f"{s.name} · {s.price}") for s in services], "service"))


@router.callback_query(F.data.startswith("service:"))
async def service_selected(callback: CallbackQuery, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    repo = BookingService(session)
    business, data = await tenant_context(state, repo)
    if business is None:
        await callback.answer(tr["start_link_hint"], show_alert=True)
        return
    service_id = int(callback.data.split(":")[1])
    service = await repo.service(business.id, service_id)
    if service is None:
        await callback.answer(tr["selection_invalid"], show_alert=True)
        return
    staff = await repo.list_staff(business.id, service_id)
    if not staff:
        await callback.message.answer(tr["no_staff"])
        await callback.answer()
        return
    await state.update_data(service_id=service_id)
    await callback.message.answer(tr["choose_staff"], reply_markup=options_keyboard([(item.id, item.name) for item in staff], "staff"))
    await callback.answer()


@router.callback_query(F.data.startswith("staff:"))
async def staff_selected(callback: CallbackQuery, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    repo = BookingService(session)
    business, data = await tenant_context(state, repo)
    if business is None:
        await callback.answer(tr["start_link_hint"], show_alert=True)
        return
    staff_id = int(callback.data.split(":")[1])
    if await repo.staff(business.id, staff_id, data.get("service_id")) is None:
        await callback.answer(tr["selection_invalid"], show_alert=True)
        return
    await state.update_data(staff_id=staff_id)
    today = datetime.now(ZoneInfo(business.timezone)).date()
    await callback.message.answer(tr["choose_date"], reply_markup=dates_keyboard(today, 14))
    await callback.answer()


@router.callback_query(F.data.startswith("date:"))
async def date_selected(callback: CallbackQuery, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    repo = BookingService(session)
    business, data = await tenant_context(state, repo)
    if business is None:
        await callback.answer(tr["business_missing"], show_alert=True)
        return
    day = date.fromisoformat(callback.data.split(":", 1)[1])
    local_today = datetime.now(ZoneInfo(business.timezone)).date()
    if not local_today <= day < local_today + timedelta(days=14):
        await callback.answer(tr["date_expired"], show_alert=True)
        return
    service = await repo.service(business.id, int(data["service_id"]))
    if service is None:
        await callback.answer(tr["selection_invalid"], show_alert=True)
        return
    slots = await repo.slots(business.id, int(data["staff_id"]), day, service.duration_min)
    if not slots:
        await callback.message.answer(tr["no_slots"])
    else:
        await state.update_data(day=day.isoformat())
        await callback.message.answer(tr["choose_time"], reply_markup=slots_keyboard(slots))
    await callback.answer()


@router.callback_query(F.data.startswith("slot:"))
async def slot_selected(callback: CallbackQuery, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    repo = BookingService(session)
    business, data = await tenant_context(state, repo)
    if business is None:
        await callback.answer(tr["business_missing"], show_alert=True)
        return
    local_start = datetime.fromisoformat(callback.data.split(":", 1)[1])
    if local_start.date().isoformat() != data.get("day"):
        await callback.answer(tr["date_invalid"], show_alert=True)
        return
    service = await repo.service(business.id, int(data["service_id"]))
    if service is None:
        await callback.answer(tr["selection_invalid"], show_alert=True)
        return
    await state.update_data(local_start=local_start.isoformat())
    builder = options_keyboard([("yes", tr["confirm"])], "confirm")
    await callback.message.answer(f"{service.name} · {local_start:%d.%m %H:%M} · {service.price}", reply_markup=builder)
    await callback.answer()


@router.callback_query(F.data == "confirm:yes")
async def confirm_booking(callback: CallbackQuery, state: FSMContext, session: AsyncSession, tr: dict, bot) -> None:
    repo = BookingService(session)
    business, data = await tenant_context(state, repo)
    if business is None:
        await callback.answer(tr["business_missing"], show_alert=True)
        return
    customer = await repo.get_customer(business.id, callback.from_user.id)
    if customer is None:
        await callback.answer(tr["phone_required"], show_alert=True)
        return
    local_start = datetime.fromisoformat(data["local_start"])
    # Recheck availability immediately before insert; PostgreSQL exclusion constraint handles concurrent requests.
    service = await repo.service(business.id, int(data["service_id"]))
    available = await repo.slots(business.id, int(data["staff_id"]), local_start.date(), service.duration_min) if service else []
    if local_start not in available:
        await callback.message.answer(tr["no_slots"])
        await callback.answer()
        return
    try:
        booking = await repo.create(business.id, customer.id, int(data["staff_id"]), int(data["service_id"]), local_start)
    except ValueError:
        await callback.message.answer(tr["no_slots"])
        await callback.answer()
        return
    from app.services.reminders import enqueue_reminders
    await enqueue_reminders(repo, business.id, booking)
    details = await repo.booking_details(business.id, booking.id)
    when = booking.start_at.astimezone(ZoneInfo(business.timezone)).strftime("%d.%m.%Y %H:%M")
    await callback.message.answer(tr["booking_done"].format(when=when))
    if details:
        _, customer, _, service = details
        recipients = set(await repo.booking_notice_recipients(business.id)) | {business.owner_tg_id}
        for recipient in recipients:
            try:
                await bot.send_message(recipient, tr["owner_notice"].format(when=when, customer=customer.name, service=service.name))
            except Exception:
                logger.exception("Failed to notify business admin", extra={"business_id": business.id, "booking_id": booking.id, "recipient_id": recipient})
    await callback.answer()


@router.message(Command("my_bookings"))
@router.message(F.text.in_({"Mening navbatlarim", "Мои записи"}))
async def my_bookings(message: Message, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    repo = BookingService(session)
    business, _ = await tenant_context(state, repo)
    if business is None:
        await message.answer(tr["start_link_hint"])
        return
    customer = await repo.get_customer(business.id, message.from_user.id)
    bookings = await repo.customer_bookings(business.id, customer.id) if customer else []
    if not bookings:
        await message.answer(tr["no_bookings"])
        return
    zone = ZoneInfo(business.timezone)
    for booking in bookings:
        local = booking.start_at.astimezone(zone)
        await message.answer(f"#{booking.id} · {local:%d.%m.%Y %H:%M} · {booking.status}", reply_markup=bookings_keyboard([booking], business.timezone))


@router.callback_query(F.data.startswith("cancel:"))
async def cancel_booking(callback: CallbackQuery, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    repo = BookingService(session)
    business, _ = await tenant_context(state, repo)
    customer = await repo.get_customer(business.id, callback.from_user.id) if business else None
    cancelled = await repo.cancel_booking(business.id, customer.id, int(callback.data.split(":")[1])) if business and customer else False
    await callback.message.answer(tr["cancelled"] if cancelled else tr["no_bookings"])
    await callback.answer()
