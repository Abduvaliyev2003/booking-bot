from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import logging
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Business, Customer, Service, Staff
from app.repositories.booking import BookingRepository
from app.repositories.reminder import ReminderRepository
from app.services.slots import TimeRange, calculate_slots, get_free_slots, merge_staff_slots
from app.utils.slug import slugify
from app.services.limits import can_create_booking
from app.utils.i18n import translator


BOOKING_HORIZON_DAYS = 14
CANCELLATION_CUTOFF = timedelta(hours=1)
logger = logging.getLogger(__name__)


class BookingConflictError(Exception):
    """The requested time is no longer available."""


class BookingLimitReachedError(Exception):
    """The business has reached its monthly plan booking limit."""


class BookingService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = BookingRepository(session)
        self.reminders = ReminderRepository(session)

    async def business_by_slug(self, slug: str) -> Business | None:
        return await self.repo.business_by_slug(slug)

    async def business_by_id(self, business_id: int) -> Business | None:
        return await self.repo.business_by_id(business_id)

    async def get_customer(self, business_id: int, tg_id: int) -> Customer | None:
        return await self.repo.get_customer(business_id, tg_id)

    async def save_customer(self, business_id: int, tg_id: int, name: str, phone: str, language: str) -> Customer:
        return await self.repo.save_customer(business_id, tg_id, name, phone, language)

    async def list_services(self, business_id: int) -> list[Service]:
        return await self.repo.list_services(business_id)

    async def list_staff(self, business_id: int, service_id: int) -> list[Staff]:
        return await self.repo.list_staff(business_id, service_id)

    async def service(self, business_id: int, service_id: int) -> Service | None:
        return await self.repo.service(business_id, service_id)

    async def staff(self, business_id: int, staff_id: int, service_id: int | None = None) -> Staff | None:
        return await self.repo.staff(business_id, staff_id, service_id)

    async def add_reminders(self, business_id: int, booking: Booking) -> None:
        await self.repo.add_reminders(business_id, booking)

    async def customer_bookings(self, business_id: int, customer_id: int) -> list[Booking]:
        return await self.repo.customer_bookings(business_id, customer_id)

    async def cancel_booking(self, business_id: int, customer_id: int, booking_id: int) -> bool:
        cancelled = await self.repo.cancel_booking(
            business_id, customer_id, booking_id,
            datetime.now(timezone.utc) + CANCELLATION_CUTOFF,
        )
        if cancelled:
            await self.reminders.cancel_pending_for_booking(business_id, booking_id)
        return cancelled

    async def admin_bookings(
        self, business_id: int, start_utc: datetime, end_utc: datetime, *,
        staff_id: int | None = None, offset: int = 0, limit: int = 8,
    ) -> list[tuple[Booking, Customer, Service, Staff]]:
        return await self.repo.admin_bookings(
            business_id, start_utc, end_utc, staff_id=staff_id, offset=offset, limit=limit,
        )

    async def admin_booking_summary(
        self, business_id: int, start_utc: datetime, end_utc: datetime, *, staff_id: int | None = None,
    ) -> tuple[int, Decimal]:
        return await self.repo.admin_booking_summary(business_id, start_utc, end_utc, staff_id=staff_id)

    async def active_staff(self, business_id: int) -> list[Staff]:
        return await self.repo.active_staff_for_business(business_id)

    async def transition_booking_status(
        self, business_id: int, booking_id: int, status: str,
    ) -> tuple[Booking, Customer, Service, Staff] | None:
        updated = await self.repo.transition_booking_status(
            business_id, booking_id, status, datetime.now(timezone.utc),
        )
        if updated is not None and status in {"cancelled", "done", "no_show"}:
            await self.reminders.cancel_pending_for_booking(business_id, booking_id)
        return updated

    async def search_customers(
        self, business_id: int, query: str | None, *, offset: int = 0, limit: int = 10,
    ) -> tuple[list[tuple[Customer, int]], int]:
        return await self.repo.search_customers(business_id, query, offset=offset, limit=limit)

    async def customer_profile(self, business_id: int, customer_id: int) -> tuple[Customer, list[tuple[Booking, Service, Staff]], int, int] | None:
        return await self.repo.customer_profile(business_id, customer_id)

    async def customer_booking_details(self, business_id: int, customer_id: int) -> list[tuple[Booking, Service, Staff]]:
        return await self.repo.customer_booking_details(business_id, customer_id)

    async def customer_booking_detail(self, business_id: int, customer_id: int, booking_id: int) -> tuple[Booking, Service, Staff] | None:
        return await self.repo.customer_booking_detail(business_id, customer_id, booking_id)

    async def owner_business(self, tg_id: int) -> Business | None:
        return await self.repo.owner_business(tg_id)

    async def bookings_for_day(self, business_id: int, start_utc: datetime, end_utc: datetime) -> list[Booking]:
        return await self.repo.bookings_for_day(business_id, start_utc, end_utc)

    async def booking_details(self, business_id: int, booking_id: int) -> tuple[Booking, Customer, Staff, Service] | None:
        return await self.repo.booking_details(business_id, booking_id)

    async def booking_notice_recipients(self, business_id: int) -> list[int]:
        return await self.repo.booking_notice_recipients(business_id)

    async def notify_booking_created(
        self, bot: Any, business: Business, booking: Booking, customer: Customer,
        staff: Staff, service: Service,
    ) -> None:
        local_start = booking.start_at.astimezone(ZoneInfo(business.timezone))
        notice = translator(customer.language)(
            "owner_booking_notice", customer=customer.name, phone=customer.phone or "—",
            service=service.name, when=local_start.strftime("%d.%m.%Y %H:%M"),
        )
        recipients = set(await self.booking_notice_recipients(business.id)) | {business.owner_tg_id}
        for recipient_id in recipients:
            try:
                await bot.send_message(recipient_id, notice)
            except Exception:
                logger.exception("Failed to notify booking recipient", extra={
                    "business_id": business.id, "booking_id": booking.id, "recipient_id": recipient_id,
                })

    async def create_service(self, business_id: int, name: str, price: Decimal, duration_min: int) -> Service:
        return await self.repo.create_service(business_id, name, price, duration_min)

    async def deactivate_service(self, business_id: int, service_id: int) -> bool:
        return await self.repo.deactivate_service(business_id, service_id)

    async def create_staff(self, business_id: int, name: str) -> Staff:
        return await self.repo.create_staff(business_id, name)

    async def set_staff_service(self, business_id: int, staff_id: int, service_id: int) -> None:
        await self.repo.set_staff_service(business_id, staff_id, service_id)

    async def set_working_hours(self, business_id: int, staff_id: int, weekday: int, start: time, end: time) -> None:
        await self.repo.set_working_hours(business_id, staff_id, weekday, start, end)

    async def add_day_off(self, business_id: int, staff_id: int, day: date) -> bool:
        return await self.repo.add_day_off(business_id, staff_id, day)

    async def register_business(self, *, owner_tg_id: int, name: str, phone: str, timezone_name: str) -> Business:
        base = slugify(name)
        slug = base
        suffix = 2
        while await self.repo.slug_exists(slug):
            slug = f"{base[:70-len(str(suffix))-1]}-{suffix}"
            suffix += 1
        return await self.repo.create_business(owner_tg_id=owner_tg_id, name=name, phone=phone, timezone_name=timezone_name, slug=slug)

    async def slots(self, business_id: int, staff_id: int, day: date, duration_min: int) -> list[datetime]:
        business = await self.repo.business_by_id(business_id)
        if business is None:
            return []
        hours, bookings, is_day_off = await self.repo.availability_data(business_id, staff_id, day)
        zone = ZoneInfo(business.timezone)
        busy = [TimeRange(b.start_at.astimezone(zone).replace(tzinfo=None), b.end_at.astimezone(zone).replace(tzinfo=None)) for b in bookings]
        result: list[datetime] = []
        for period in hours:
            result.extend(calculate_slots(day=day, start_time=period.start_time, end_time=period.end_time,
                duration_min=duration_min, busy_ranges=busy, is_day_off=is_day_off))
        now_local = datetime.now(zone).replace(tzinfo=None)
        valid_local_times: list[datetime] = []
        for slot in sorted(set(result)):
            aware = slot.replace(tzinfo=zone)
            # Round-trip rejects wall-clock times skipped by a daylight-saving transition.
            if aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == slot and slot > now_local:
                valid_local_times.append(slot)
        return valid_local_times

    async def available_slots(
        self, business_id: int, service_id: int, day: date, *, staff_id: int | None = None,
        now: datetime | None = None,
    ) -> list[tuple[datetime, Staff]]:
        """List UTC starts and a suitable staff member for each start."""
        business = await self.repo.business_by_id(business_id)
        service = await self.repo.service(business_id, service_id)
        if business is None or service is None:
            return []
        local_today = datetime.now(ZoneInfo(business.timezone)).date()
        if not local_today <= day < local_today + timedelta(days=BOOKING_HORIZON_DAYS):
            return []
        candidates = await self.repo.list_staff(business_id, service_id)
        if staff_id is not None:
            selected = await self.repo.staff(business_id, staff_id, service_id)
            if selected is None:
                return []
            candidates = [selected]
        slots_by_staff: dict[int, list[datetime]] = {}
        members = {member.id: member for member in candidates}
        for member in candidates:
            hours, bookings, is_day_off = await self.repo.availability_data(business_id, member.id, day)
            if not hours or is_day_off:
                continue
            slots_by_staff[member.id] = get_free_slots(
                date=day,
                service_duration_min=service.duration_min,
                working_hours=hours,
                busy_intervals=[TimeRange(item.start_at, item.end_at) for item in bookings],
                day_off=is_day_off,
                tz=business.timezone,
                now=now,
            )
        return [(instant, members[staff_id]) for instant, staff_id in merge_staff_slots(slots_by_staff)]

    async def create_booking(
        self, *, business_id: int, customer_id: int, service_id: int,
        start_at: datetime, staff_id: int | None = None,
    ) -> tuple[Booking, Staff, Service]:
        """Recheck a slot under an advisory lock, then insert in the caller's transaction."""
        business = await self.repo.business_by_id(business_id)
        customer = await self.repo.customer_by_id(business_id, customer_id)
        service = await self.repo.service(business_id, service_id)
        if business is None or customer is None or service is None or start_at.tzinfo is None:
            raise ValueError("invalid_selection")
        local_now = datetime.now(ZoneInfo(business.timezone))
        month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        month_start_utc = month_start.astimezone(timezone.utc)
        next_month_utc = next_month.astimezone(timezone.utc)
        await self.repo.lock_business_month(business_id, month_start.strftime("%Y-%m"))
        plan = await self.repo.plan_for_business(business_id)
        used = await self.repo.monthly_booking_count(business_id, month_start_utc, next_month_utc)
        if not can_create_booking(plan, used):
            raise BookingLimitReachedError
        utc_start = start_at.astimezone(timezone.utc)
        local_day = utc_start.astimezone(ZoneInfo(business.timezone)).date()
        if staff_id is not None:
            candidates = [await self.repo.staff(business_id, staff_id, service_id)]
        else:
            candidates = await self.repo.list_staff(business_id, service_id)
        candidates = [member for member in candidates if member is not None]
        for member in candidates:
            options = await self.available_slots(business_id, service_id, local_day, staff_id=member.id)
            if utc_start not in {instant for instant, _ in options}:
                continue
            await self.repo.lock_staff_day(business_id, member.id, local_day)
            # The lock may have been awaited while another customer committed.
            options = await self.available_slots(business_id, service_id, local_day, staff_id=member.id)
            if utc_start not in {instant for instant, _ in options}:
                continue
            try:
                booking = await self.repo.create_booking(
                    business_id=business_id, customer_id=customer_id,
                    staff_id=member.id, service=service, start_at=utc_start,
                )
            except ValueError as exc:
                if str(exc) == "slot_taken":
                    continue
                raise
            await self.repo.add_reminders(business_id, booking)
            return booking, member, service
        raise BookingConflictError

    async def create(self, business_id: int, customer_id: int, staff_id: int, service_id: int, local_start: datetime) -> Booking:
        business = await self.repo.business_by_id(business_id)
        if business is None:
            raise ValueError("invalid_selection")
        if local_start.tzinfo is None:
            local_start = local_start.replace(tzinfo=ZoneInfo(business.timezone))
        booking, _, _ = await self.create_booking(
            business_id=business_id, customer_id=customer_id, staff_id=staff_id,
            service_id=service_id, start_at=local_start,
        )
        return booking
