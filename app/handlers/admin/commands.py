import logging
from datetime import datetime, time, timedelta, timezone
from datetime import date as date_type
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.booking import BookingService
from app.services.catalog import CatalogService, StaffLimitReachedError
from app.keyboards.billing import upgrade_keyboard
from app.utils.i18n import translator
from app.states.flows import RemoveServiceFlow, ServiceFlow, StaffFlow

router = Router(name="admin")
logger = logging.getLogger(__name__)


async def owned_business(message: Message, session: AsyncSession):
    return await BookingService(session).owner_business(message.from_user.id)


@router.message(Command("admin"))
async def admin_help(message: Message, session: AsyncSession, tr: dict) -> None:
    if await owned_business(message, session):
        await message.answer(tr["admin_menu"])
    else:
        await message.answer(tr["business_not_registered"])


@router.message(Command("add_service"))
async def add_service(message: Message, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    if not await owned_business(message, session):
        await message.answer(tr["owner_only"])
        return
    await state.set_state(ServiceFlow.name)
    await message.answer(tr["service_name"])


@router.message(ServiceFlow.name)
async def service_name(message: Message, state: FSMContext, tr: dict) -> None:
    await state.update_data(service_name=(message.text or "").strip())
    await state.set_state(ServiceFlow.price)
    await message.answer(tr["service_price"])


@router.message(ServiceFlow.price)
async def service_price(message: Message, state: FSMContext, tr: dict) -> None:
    try:
        price = Decimal((message.text or "").strip())
        if price < 0:
            raise InvalidOperation
    except InvalidOperation:
        await message.answer(tr["service_price"])
        return
    await state.update_data(service_price=str(price))
    await state.set_state(ServiceFlow.duration)
    await message.answer(tr["service_duration"])


@router.message(ServiceFlow.duration)
async def service_duration(message: Message, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    try:
        duration = int((message.text or "").strip())
        if not 1 <= duration <= 1440:
            raise ValueError
    except ValueError:
        await message.answer(tr["service_duration"])
        return
    business = await owned_business(message, session)
    data = await state.get_data()
    service = await BookingService(session).create_service(business.id, data["service_name"], Decimal(data["service_price"]), duration)
    await state.clear()
    await message.answer(tr["service_added"].format(id=service.id))


@router.message(Command("remove_service"))
async def remove_service_prompt(message: Message, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    if await owned_business(message, session):
        await state.set_state(RemoveServiceFlow.service_id)
        await message.answer(tr["service_id"])


@router.message(RemoveServiceFlow.service_id)
async def remove_service_id(message: Message, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    try:
        service_id = int((message.text or "").strip())
    except ValueError:
        await message.answer(tr["service_id"])
        return
    business = await owned_business(message, session)
    removed = await BookingService(session).deactivate_service(business.id, service_id) if business else False
    await state.clear()
    await message.answer(tr["service_removed"] if removed else tr["service_id"])


@router.message(Command("add_staff"))
async def add_staff(message: Message, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    if not await owned_business(message, session):
        await message.answer(tr["owner_only"])
        return
    await state.set_state(StaffFlow.name)
    await message.answer(tr["staff_name"])


@router.message(StaffFlow.name)
async def staff_name(message: Message, state: FSMContext, tr: dict) -> None:
    await state.update_data(staff_name=(message.text or "").strip())
    await state.set_state(StaffFlow.service_id)
    await message.answer(tr["staff_service"])


@router.message(StaffFlow.service_id)
async def staff_service(message: Message, state: FSMContext, session: AsyncSession, tr: dict) -> None:
    try:
        service_id = int((message.text or "").strip())
    except ValueError:
        await message.answer(tr["staff_service"])
        return
    repo = BookingService(session)
    business = await owned_business(message, session)
    if not business or not await repo.service(business.id, service_id):
        await message.answer(tr["staff_service"])
        return
    data = await state.get_data()
    try:
        staff = await CatalogService(session).add_staff(business.id, data["staff_name"])
    except StaffLimitReachedError:
        await state.clear()
        lang = "ru" if (message.from_user.language_code or "").lower().startswith("ru") else "uz"
        await message.answer(translator(lang)("admin_staff_limit"), reply_markup=upgrade_keyboard(translator(lang)))
        return
    await repo.set_staff_service(business.id, staff.id, service_id)
    await state.clear()
    await message.answer(tr["staff_added"].format(id=staff.id))


@router.message(Command("set_hours"))
async def set_hours(message: Message, session: AsyncSession, tr: dict) -> None:
    business = await owned_business(message, session)
    parts = (message.text or "").split()
    if not business or len(parts) != 5:
        await message.answer(tr["hours_args"])
        return
    try:
        staff_id, weekday = int(parts[1]), int(parts[2])
        start, end = time.fromisoformat(parts[3]), time.fromisoformat(parts[4])
        if not 0 <= weekday <= 6 or end <= start:
            raise ValueError
    except ValueError:
        await message.answer(tr["hours_args"])
        return
    if not await BookingService(session).staff(business.id, staff_id):
        await message.answer(tr["hours_args"])
        return
    await BookingService(session).set_working_hours(business.id, staff_id, weekday, start, end)
    await message.answer(tr["hours_saved"])


@router.message(Command("today"))
async def today(message: Message, session: AsyncSession, tr: dict) -> None:
    business = await owned_business(message, session)
    if not business:
        await message.answer(tr["business_not_registered"])
        return
    zone = ZoneInfo(business.timezone)
    day = datetime.now(zone).date()
    start = datetime.combine(day, time.min, zone).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    repo = BookingService(session)
    bookings = await repo.bookings_for_day(business.id, start, end)
    if not bookings:
        await message.answer(tr["today_empty"])
        return
    for booking in bookings:
        details = await repo.booking_details(business.id, booking.id)
        if details:
            _, customer, staff, service = details
            local = booking.start_at.astimezone(zone)
            await message.answer(f"{local:%H:%M} · {service.name} · {staff.name} · {customer.name} ({customer.phone}) · {booking.status}")


@router.message(Command("day_off"))
async def day_off(message: Message, session: AsyncSession, tr: dict) -> None:
    business = await owned_business(message, session)
    parts = (message.text or "").split()
    if not business or len(parts) != 3:
        await message.answer(tr["day_off_prompt"])
        return
    try:
        staff_id = int(parts[1])
        day = date_type.fromisoformat(parts[2])
        added = await BookingService(session).add_day_off(business.id, staff_id, day)
        await message.answer(tr["day_off_saved"] if added else tr["day_off_invalid"])
    except ValueError as exc:
        logger.exception("Failed to add staff day off", exc_info=exc)
        await message.answer(tr["day_off_invalid"])
