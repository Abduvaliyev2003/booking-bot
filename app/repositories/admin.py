from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Date, and_, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Customer, Service, Staff


class AdminRepository:
    """Tenant-scoped read models for the business admin API."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def bookings(
        self, business_id: int, start: datetime, end: datetime, *, staff_id: int | None,
        status: str | None, offset: int, limit: int,
    ) -> tuple[list[tuple[Booking, Customer, Service, Staff]], int]:
        filters = [Booking.business_id == business_id, Booking.start_at >= start, Booking.start_at < end]
        if staff_id is not None:
            filters.append(Booking.staff_id == staff_id)
        if status is not None:
            filters.append(Booking.status == status)
        total = int(await self.session.scalar(select(func.count(Booking.id)).where(*filters)) or 0)
        stmt = select(Booking, Customer, Service, Staff).join(
            Customer, and_(Customer.business_id == business_id, Customer.id == Booking.customer_id),
        ).join(Service, and_(Service.business_id == business_id, Service.id == Booking.service_id)).join(
            Staff, and_(Staff.business_id == business_id, Staff.id == Booking.staff_id),
        ).where(*filters).order_by(Booking.start_at, Booking.id).offset(offset).limit(limit)
        return [tuple(row) for row in (await self.session.execute(stmt)).all()], total

    async def customers(
        self, business_id: int, query_text: str | None, *, offset: int, limit: int,
    ) -> tuple[list[tuple[Customer, int, int, datetime | None]], int]:
        filters = [Customer.business_id == business_id]
        if query_text:
            pattern = f"%{query_text.strip()}%"
            filters.append(or_(Customer.name.ilike(pattern), Customer.phone.ilike(pattern)))
        total = int(await self.session.scalar(select(func.count(Customer.id)).where(*filters)) or 0)
        visits = func.count(case((Booking.status == "done", Booking.id))).label("visits")
        no_shows = func.count(case((Booking.status == "no_show", Booking.id))).label("no_shows")
        last_visit = func.max(case((Booking.status == "done", Booking.start_at))).label("last_visit")
        stmt = select(Customer, visits, no_shows, last_visit).outerjoin(
            Booking, and_(Booking.business_id == business_id, Booking.customer_id == Customer.id),
        ).where(*filters).group_by(Customer.id).order_by(Customer.name, Customer.id).offset(offset).limit(limit)
        rows = (await self.session.execute(stmt)).all()
        return [(customer, int(visits or 0), int(no_shows or 0), last_visit) for customer, visits, no_shows, last_visit in rows], total

    async def customer_metrics(self, business_id: int, customer_id: int) -> tuple[int, int, datetime | None] | None:
        row = (await self.session.execute(select(
            func.count(case((Booking.status == "done", Booking.id))),
            func.count(case((Booking.status == "no_show", Booking.id))),
            func.max(case((Booking.status == "done", Booking.start_at))),
        ).select_from(Customer).outerjoin(
            Booking, and_(Booking.business_id == business_id, Booking.customer_id == Customer.id),
        ).where(Customer.business_id == business_id, Customer.id == customer_id))).one()
        if not await self.session.scalar(select(Customer.id).where(Customer.business_id == business_id, Customer.id == customer_id)):
            return None
        visits, no_shows, last_visit = row
        return int(visits or 0), int(no_shows or 0), last_visit

    async def stats(
        self, business_id: int, start: datetime, end: datetime, timezone_name: str,
        revenue_statuses: tuple[str, ...] = ("done",),
    ) -> dict[str, object]:
        filters = [Booking.business_id == business_id, Booking.start_at >= start, Booking.start_at < end]
        total, revenue, no_shows = (await self.session.execute(select(
            func.count(Booking.id),
            func.coalesce(func.sum(case((Booking.status.in_(revenue_statuses), Booking.price), else_=0)), 0),
            func.count(case((Booking.status == "no_show", Booking.id))),
        ).where(*filters))).one()
        status_rows = (await self.session.execute(select(Booking.status, func.count(Booking.id)).where(*filters).group_by(Booking.status))).all()
        base = select(Booking).where(*filters).subquery()
        local_day = cast(func.timezone(timezone_name, base.c.start_at), Date)
        day_rows = (await self.session.execute(select(
            local_day.label("day"), func.count(base.c.id),
            func.coalesce(func.sum(case((base.c.status.in_(revenue_statuses), base.c.price), else_=0)), 0),
        ).group_by(local_day).order_by(local_day))).all()
        top_rows = (await self.session.execute(select(
            Service.name, func.count(Booking.id),
            func.coalesce(func.sum(case((Booking.status.in_(revenue_statuses), Booking.price), else_=0)), 0),
        ).join(Service, and_(Service.business_id == business_id, Service.id == Booking.service_id))
            .where(*filters).group_by(Service.id, Service.name).order_by(func.count(Booking.id).desc()).limit(10))).all()
        staff_rows = (await self.session.execute(select(
            Staff.name, func.count(Booking.id),
            func.coalesce(func.sum(case((Booking.status.in_(revenue_statuses), Booking.price), else_=0)), 0),
        ).join(Staff, and_(Staff.business_id == business_id, Staff.id == Booking.staff_id))
            .where(*filters).group_by(Staff.id, Staff.name).order_by(func.count(Booking.id).desc()))).all()
        count = int(total or 0)
        return {
            "bookings_total": count,
            "bookings_by_status": {str(status): int(number) for status, number in status_rows},
            "revenue": Decimal(revenue or 0),
            "top_services": [{"name": name, "count": int(number), "revenue": Decimal(amount or 0)} for name, number, amount in top_rows],
            "by_staff": [{"name": name, "count": int(number), "revenue": Decimal(amount or 0)} for name, number, amount in staff_rows],
            "by_day": [{"date": day, "count": int(number), "revenue": Decimal(amount or 0)} for day, number, amount in day_rows],
            "no_show_rate": (int(no_shows or 0) / count) if count else 0.0,
        }
