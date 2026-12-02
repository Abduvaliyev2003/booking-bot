from datetime import date, time

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DayOff, Staff, WorkingHours


class WorkingHoursRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_staff(self, business_id: int, staff_id: int) -> list[WorkingHours]:
        query = select(WorkingHours).where(
            WorkingHours.business_id == business_id,
            WorkingHours.staff_id == staff_id,
        ).order_by(WorkingHours.weekday)
        return list((await self.session.scalars(query)).all())

    async def replace_weekdays(
        self, business_id: int, staff_id: int, weekdays: list[int], start_time: time, end_time: time,
    ) -> None:
        staff = await self.session.scalar(select(Staff.id).where(
            Staff.business_id == business_id, Staff.id == staff_id, Staff.is_active.is_(True),
        ))
        if staff is None:
            raise ValueError("invalid_staff")
        if not weekdays or any(day < 0 or day > 6 for day in weekdays) or end_time <= start_time:
            raise ValueError("invalid_hours")
        await self.session.execute(delete(WorkingHours).where(
            WorkingHours.business_id == business_id,
            WorkingHours.staff_id == staff_id,
            WorkingHours.weekday.in_(weekdays),
        ))
        self.session.add_all([
            WorkingHours(
                business_id=business_id, staff_id=staff_id, weekday=weekday,
                start_time=start_time, end_time=end_time,
            )
            for weekday in sorted(set(weekdays))
        ])
        await self.session.flush()

    async def replace_all(self, business_id: int, staff_id: int, hours: list[tuple[int, time, time]]) -> bool:
        staff = await self.session.scalar(select(Staff.id).where(Staff.business_id == business_id, Staff.id == staff_id))
        if staff is None:
            return False
        await self.session.execute(delete(WorkingHours).where(
            WorkingHours.business_id == business_id, WorkingHours.staff_id == staff_id,
        ))
        self.session.add_all(WorkingHours(
            business_id=business_id, staff_id=staff_id, weekday=weekday,
            start_time=start, end_time=end,
        ) for weekday, start, end in hours)
        await self.session.flush()
        return True

    async def delete_day_off(self, business_id: int, day_off_id: int) -> bool:
        from sqlalchemy import delete as sql_delete
        stmt = sql_delete(DayOff).where(DayOff.id == day_off_id).where(
            DayOff.staff_id.in_(select(Staff.id).where(Staff.business_id == business_id)),
        )
        result = await self.session.execute(stmt)
        return bool(result.rowcount)

    async def list_days_off(self, business_id: int, staff_id: int) -> list[DayOff]:
        query = select(DayOff).join(Staff, Staff.id == DayOff.staff_id).where(
            Staff.business_id == business_id, DayOff.staff_id == staff_id,
        ).order_by(DayOff.day)
        return list((await self.session.scalars(query)).all())

    async def add_day_off(self, business_id: int, staff_id: int, day: date, reason: str) -> bool:
        staff = await self.session.scalar(select(Staff.id).where(
            Staff.business_id == business_id, Staff.id == staff_id, Staff.is_active.is_(True),
        ))
        if staff is None:
            raise ValueError("invalid_staff")
        existing = await self.session.scalar(select(DayOff.id).join(Staff, Staff.id == DayOff.staff_id).where(
            Staff.business_id == business_id, DayOff.staff_id == staff_id, DayOff.day == day,
        ))
        if existing is not None:
            return False
        self.session.add(DayOff(staff_id=staff_id, day=day, reason=reason[:255]))
        await self.session.flush()
        return True
