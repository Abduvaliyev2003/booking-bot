from datetime import date, datetime, time, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Business, Customer, Service, Staff
from app.repositories.booking import BookingRepository
from app.services.slots import TimeRange, calculate_slots
from app.utils.slug import slugify


class BookingService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = BookingRepository(session)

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
        return await self.repo.cancel_booking(business_id, customer_id, booking_id)

    async def owner_business(self, tg_id: int) -> Business | None:
        return await self.repo.owner_business(tg_id)

    async def bookings_for_day(self, business_id: int, start_utc: datetime, end_utc: datetime) -> list[Booking]:
        return await self.repo.bookings_for_day(business_id, start_utc, end_utc)

    async def booking_details(self, business_id: int, booking_id: int) -> tuple[Booking, Customer, Staff, Service] | None:
        return await self.repo.booking_details(business_id, booking_id)

    async def booking_notice_recipients(self, business_id: int) -> list[int]:
        return await self.repo.booking_notice_recipients(business_id)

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

    async def create(self, business_id: int, customer_id: int, staff_id: int, service_id: int, local_start: datetime) -> Booking:
        business = await self.repo.business_by_id(business_id)
        service = await self.repo.service(business_id, service_id)
        if business is None or service is None or await self.repo.staff(business_id, staff_id, service_id) is None:
            raise ValueError("invalid_selection")
        start_utc = local_start.replace(tzinfo=ZoneInfo(business.timezone)).astimezone(timezone.utc)
        return await self.repo.create_booking(business_id=business_id, customer_id=customer_id, staff_id=staff_id, service=service, start_at=start_utc)
