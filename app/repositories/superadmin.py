from datetime import date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Business, Customer, Plan


class SuperAdminRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def stats(self, start_today: datetime, start_tomorrow: datetime, month_start: datetime) -> dict[str, int]:
        business_count = await self.session.scalar(select(func.count(Business.id))) or 0
        active_count = await self.session.scalar(select(func.count(Business.id)).where(Business.status == "active")) or 0
        today_count = await self.session.scalar(select(func.count(Booking.id)).where(Booking.start_at >= start_today, Booking.start_at < start_tomorrow)) or 0
        month_count = await self.session.scalar(select(func.count(Booking.id)).where(Booking.created_at >= month_start)) or 0
        customer_count = await self.session.scalar(select(func.count(Customer.id)).where(Customer.created_at >= start_today, Customer.created_at < start_tomorrow)) or 0
        return {"businesses": int(business_count), "active": int(active_count), "today_bookings": int(today_count), "month_bookings": int(month_count), "new_customers": int(customer_count)}

    async def businesses(self, *, offset: int, limit: int) -> tuple[list[tuple[Business, Plan | None, int]], int]:
        count = int(await self.session.scalar(select(func.count(Business.id))) or 0)
        stmt = (select(Business, Plan, func.count(Booking.id)).outerjoin(Plan, Plan.id == Business.plan_id)
            .outerjoin(Booking, Booking.business_id == Business.id).group_by(Business.id, Plan.id)
            .order_by(Business.created_at.desc()).offset(offset).limit(limit))
        rows = list((await self.session.execute(stmt)).all())
        return rows, count

    async def set_status(self, business_id: int, status: str) -> Business | None:
        stmt = update(Business).where(Business.id == business_id).values(status=status).returning(Business)
        return await self.session.scalar(stmt)

    async def set_plan(self, business_id: int, plan_id: int) -> Business | None:
        stmt = update(Business).where(Business.id == business_id).values(plan_id=plan_id).returning(Business)
        return await self.session.scalar(stmt)

    async def plans(self) -> list[Plan]:
        return list((await self.session.scalars(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.id))).all())

    async def business(self, business_id: int) -> Business | None:
        return await self.session.scalar(select(Business).where(Business.id == business_id))

    async def notify_admin_ids(self) -> list[int]:
        return []
