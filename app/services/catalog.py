from datetime import date, time
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DayOff, Service, Staff, WorkingHours
from app.repositories.business import BusinessRepository
from app.repositories.service import ServiceRepository
from app.repositories.staff import StaffRepository
from app.repositories.working_hours import WorkingHoursRepository
from app.services.limits import can_add_staff


class StaffLimitReachedError(Exception):
    """The business plan does not allow another active staff member."""


class CatalogService:
    def __init__(self, session: AsyncSession) -> None:
        self.services = ServiceRepository(session)
        self.staff = StaffRepository(session)
        self.hours = WorkingHoursRepository(session)
        self.businesses = BusinessRepository(session)

    async def list_services(self, business_id: int, *, include_inactive: bool = False) -> list[Service]:
        return await self.services.list_for_business(business_id, include_inactive=include_inactive)

    async def service(self, business_id: int, service_id: int) -> Service | None:
        return await self.services.get(business_id, service_id)

    async def add_service(self, business_id: int, name: str, price: Decimal, duration_min: int) -> Service:
        if not name.strip() or price <= 0 or duration_min <= 0 or duration_min % 5:
            raise ValueError("invalid_service")
        return await self.services.create(business_id, name.strip()[:200], price, duration_min)

    async def update_service(
        self, business_id: int, service_id: int, *, name: str | None = None,
        price: Decimal | None = None, duration_min: int | None = None,
    ) -> Service | None:
        if name is not None and not name.strip():
            raise ValueError("invalid_service_name")
        if price is not None and price <= 0:
            raise ValueError("invalid_service_price")
        if duration_min is not None and (duration_min <= 0 or duration_min % 5):
            raise ValueError("invalid_service_duration")
        return await self.services.update(
            business_id, service_id,
            name=name.strip()[:200] if name is not None else None,
            price=price,
            duration_min=duration_min,
        )

    async def deactivate_service(self, business_id: int, service_id: int) -> bool:
        return await self.services.deactivate(business_id, service_id)

    async def list_staff(self, business_id: int, *, include_inactive: bool = False) -> list[Staff]:
        return await self.staff.list_for_business(business_id, include_inactive=include_inactive)

    async def staff_member(self, business_id: int, staff_id: int) -> Staff | None:
        return await self.staff.get(business_id, staff_id)

    async def add_staff(self, business_id: int, name: str) -> Staff:
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 200:
            raise ValueError("invalid_staff_name")
        await self.staff.acquire_staff_limit_lock(business_id)
        plan = await self.businesses.plan_for_business(business_id)
        if not can_add_staff(plan, await self.staff.count_active(business_id)):
            raise StaffLimitReachedError
        return await self.staff.create(business_id, clean_name)

    async def deactivate_staff(self, business_id: int, staff_id: int) -> bool:
        return await self.staff.deactivate(business_id, staff_id)

    async def staff_services(self, business_id: int, staff_id: int) -> list[Service]:
        if await self.staff.get(business_id, staff_id) is None:
            return []
        return await self.staff.services_for_staff(business_id, staff_id)

    async def toggle_staff_service(self, business_id: int, staff_id: int, service_id: int) -> bool:
        return await self.staff.toggle_service(business_id, staff_id, service_id)

    async def single_staff_for_service(self, business_id: int, service_id: int) -> Staff | None:
        """Return the only active service-qualified staff member, otherwise None."""
        return await self.staff.single_staff_for_service(business_id, service_id)

    async def schedule(self, business_id: int, staff_id: int) -> list[WorkingHours]:
        if await self.staff.get(business_id, staff_id) is None:
            return []
        return await self.hours.list_for_staff(business_id, staff_id)

    async def set_schedule(
        self, business_id: int, staff_id: int, weekdays: list[int], start: time, end: time,
    ) -> None:
        await self.hours.replace_weekdays(business_id, staff_id, weekdays, start, end)

    async def days_off(self, business_id: int, staff_id: int) -> list[DayOff]:
        if await self.staff.get(business_id, staff_id) is None:
            return []
        return await self.hours.list_days_off(business_id, staff_id)

    async def add_day_off(self, business_id: int, staff_id: int, day: date, reason: str) -> bool:
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValueError("invalid_day_off_reason")
        return await self.hours.add_day_off(business_id, staff_id, day, clean_reason)
