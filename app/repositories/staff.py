from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Service, Staff, StaffService


class StaffRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def acquire_staff_limit_lock(self, business_id: int) -> None:
        await self.session.execute(text("SELECT pg_advisory_xact_lock(2, :business_id)"), {"business_id": business_id})

    async def count_active(self, business_id: int) -> int:
        return int(await self.session.scalar(select(func.count(Staff.id)).where(
            Staff.business_id == business_id, Staff.is_active.is_(True),
        )) or 0)

    async def list_for_business(self, business_id: int, *, include_inactive: bool = False) -> list[Staff]:
        query = select(Staff).where(Staff.business_id == business_id)
        if not include_inactive:
            query = query.where(Staff.is_active.is_(True))
        return list((await self.session.scalars(query.order_by(Staff.id))).all())

    async def get(self, business_id: int, staff_id: int, *, active_only: bool = False) -> Staff | None:
        conditions = [Staff.business_id == business_id, Staff.id == staff_id]
        if active_only:
            conditions.append(Staff.is_active.is_(True))
        return await self.session.scalar(select(Staff).where(*conditions))

    async def create(self, business_id: int, name: str) -> Staff:
        staff = Staff(business_id=business_id, name=name, is_active=True)
        self.session.add(staff)
        await self.session.flush()
        return staff

    async def deactivate(self, business_id: int, staff_id: int) -> bool:
        staff = await self.get(business_id, staff_id, active_only=True)
        if staff is None:
            return False
        staff.is_active = False
        await self.session.flush()
        return True

    async def update(self, business_id: int, staff_id: int, *, name: str | None = None, is_active: bool | None = None) -> Staff | None:
        staff = await self.get(business_id, staff_id)
        if staff is None:
            return None
        if name is not None:
            staff.name = name
        if is_active is not None:
            staff.is_active = is_active
        await self.session.flush()
        return staff

    async def replace_services(self, business_id: int, staff_id: int, service_ids: list[int]) -> bool:
        staff = await self.get(business_id, staff_id)
        if staff is None:
            return False
        ids = sorted(set(service_ids))
        owned = set((await self.session.scalars(select(Service.id).where(
            Service.business_id == business_id, Service.id.in_(ids), Service.is_active.is_(True),
        ))).all()) if ids else set()
        if len(owned) != len(ids):
            raise ValueError("invalid_selection")
        await self.session.execute(delete(StaffService).where(StaffService.staff_id == staff_id))
        self.session.add_all(StaffService(staff_id=staff_id, service_id=service_id) for service_id in ids)
        await self.session.flush()
        return True

    async def services_for_staff(self, business_id: int, staff_id: int) -> list[Service]:
        query = select(Service).join(StaffService, StaffService.service_id == Service.id).join(
            Staff, Staff.id == StaffService.staff_id,
        ).where(Staff.business_id == business_id, Service.business_id == business_id, Staff.id == staff_id)
        return list((await self.session.scalars(query.order_by(Service.id))).all())

    async def toggle_service(self, business_id: int, staff_id: int, service_id: int) -> bool:
        staff = await self.get(business_id, staff_id, active_only=True)
        service = await self.session.scalar(select(Service).where(
            Service.business_id == business_id, Service.id == service_id, Service.is_active.is_(True),
        ))
        if staff is None or service is None:
            raise ValueError("invalid_selection")
        query = select(StaffService).join(Staff, Staff.id == StaffService.staff_id).join(
            Service, Service.id == StaffService.service_id,
        ).where(
            Staff.business_id == business_id, Staff.id == staff_id,
            Service.business_id == business_id, Service.id == service_id,
        )
        association = await self.session.scalar(query)
        if association is not None:
            await self.session.delete(association)
            await self.session.flush()
            return False
        self.session.add(StaffService(staff_id=staff_id, service_id=service_id))
        await self.session.flush()
        return True

    async def single_staff_for_service(self, business_id: int, service_id: int) -> Staff | None:
        query = select(Staff).join(StaffService, StaffService.staff_id == Staff.id).join(
            Service, Service.id == StaffService.service_id,
        ).where(
            Staff.business_id == business_id, Staff.is_active.is_(True),
            Service.business_id == business_id, Service.id == service_id, Service.is_active.is_(True),
        ).order_by(Staff.id).limit(2)
        matches = list((await self.session.scalars(query)).all())
        return matches[0] if len(matches) == 1 else None
