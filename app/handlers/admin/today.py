from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.repositories.business_user import BusinessUserRepository
from app.keyboards.admin import admin_bookings_keyboard
from app.services.booking import BookingService
from app.utils.i18n import Translator

router = Router(name="admin_today")


async def render_booking_page(
    message: Message,
    *,
    period: str,
    staff_id: int,
    page: int,
    business: Business,
    session: AsyncSession,
    t: Translator,
) -> None:
    if period not in {"today", "tomorrow"}:
        await message.answer(t("admin_booking_status_invalid"))
        return
    zone = ZoneInfo(business.timezone)
    local_day = datetime.now(zone).date() + timedelta(days=1 if period == "tomorrow" else 0)
    start_local = datetime.combine(local_day, time.min, zone)
    end_local = datetime.combine(local_day + timedelta(days=1), time.min, zone)
    service = BookingService(session)
    start_utc = start_local.astimezone(timezone.utc)
    end_utc = end_local.astimezone(timezone.utc)
    total, revenue = await service.admin_booking_summary(
        business.id, start_utc, end_utc, staff_id=staff_id or None,
    )
    page = max(0, min(page, max(0, (total - 1) // 8)))
    page_rows = await service.admin_bookings(
        business.id, start_utc, end_utc, staff_id=staff_id or None,
        offset=page * 8, limit=8,
    )
    if not page_rows:
        rows_text = t("admin_booking_list_empty")
    else:
        status_keys = {
            "pending": "booking_status_pending", "confirmed": "booking_status_confirmed",
            "cancelled": "booking_status_cancelled", "done": "booking_status_done", "no_show": "booking_status_no_show",
        }
        output: list[str] = []
        for booking, customer, item, member in page_rows:
            local = booking.start_at.astimezone(zone)
            output.append(
                f"#{booking.id} · {local:%H:%M} · {customer.name[:70]} ({customer.phone})\n"
                f"{item.name[:70]} · {member.name[:70]} · {booking.price} · {t(status_keys.get(booking.status, 'booking_status_confirmed'))}"
            )
        rows_text = "\n\n".join(output)
    staff = await service.active_staff(business.id)
    await message.answer(
        t("admin_booking_list", day=local_day.strftime("%d.%m.%Y"), bookings=rows_text,
          count=total, revenue=revenue),
        reply_markup=admin_bookings_keyboard(
            page_rows, staff, period=period, staff_id=staff_id, page=page, total=total, t=t,
        ),
    )


@router.message(LocalizedText("admin_today"), IsBusinessAdmin())
async def today(message: Message, business: Business, session: AsyncSession, t: Translator) -> None:
    await render_booking_page(message, period="today", staff_id=0, page=0, business=business, session=session, t=t)


@router.message(Command("today"))
async def today_command(message: Message, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    selected = business
    repository = BusinessUserRepository(session)
    if selected is None or (
        selected.owner_tg_id != message.from_user.id
        and await repository.role_for(selected.id, message.from_user.id) not in {"owner", "admin"}
    ):
        available = await repository.businesses_for_user(message.from_user.id)
        selected = available[0] if available else None
    if selected is None:
        await message.answer(t("admin_forbidden"))
        return
    await state.update_data(business_id=selected.id, business_slug=selected.slug)
    await render_booking_page(message, period="today", staff_id=0, page=0, business=selected, session=session, t=t)


@router.message(LocalizedText("admin_tomorrow"), IsBusinessAdmin())
async def tomorrow(message: Message, business: Business, session: AsyncSession, t: Translator) -> None:
    await render_booking_page(message, period="tomorrow", staff_id=0, page=0, business=business, session=session, t=t)
