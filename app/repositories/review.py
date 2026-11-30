from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Business, Customer, Review, Service, Staff


class ReviewRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def due_requests(self, now: datetime, limit: int = 100) -> list[tuple[Booking, Business, Customer, Service, Staff]]:
        stmt = (select(Booking, Business, Customer, Service, Staff)
            .join(Business, Business.id == Booking.business_id)
            .join(Customer, (Customer.id == Booking.customer_id) & (Customer.business_id == Booking.business_id))
            .join(Service, (Service.id == Booking.service_id) & (Service.business_id == Booking.business_id))
            .join(Staff, (Staff.id == Booking.staff_id) & (Staff.business_id == Booking.business_id))
            .where(Booking.status == "done", Booking.end_at <= now - timedelta(hours=2), Booking.review_requested_at.is_(None), Business.status == "active", Customer.is_active.is_(True))
            .order_by(Booking.start_at).limit(limit).with_for_update(of=Booking, skip_locked=True))
        return list((await self.session.execute(stmt)).all())

    async def mark_requested(self, business_id: int, booking_id: int, at: datetime) -> None:
        await self.session.execute(update(Booking).where(Booking.business_id == business_id, Booking.id == booking_id, Booking.review_requested_at.is_(None)).values(review_requested_at=at))

    async def save(self, *, business_id: int, booking_id: int, customer_id: int, rating: int, comment: str | None) -> Review | None:
        stmt = insert(Review).values(business_id=business_id, booking_id=booking_id, customer_id=customer_id, rating=rating, comment=comment).on_conflict_do_nothing(constraint="uq_reviews_business_booking").returning(Review)
        return await self.session.scalar(stmt)

    async def booking_for_customer(self, business_id: int, booking_id: int, tg_id: int) -> tuple[Booking, Business, Customer, Service] | None:
        stmt = (select(Booking, Business, Customer, Service).join(Business, Business.id == Booking.business_id)
            .join(Customer, (Customer.id == Booking.customer_id) & (Customer.business_id == Booking.business_id))
            .join(Service, (Service.id == Booking.service_id) & (Service.business_id == Booking.business_id))
            .where(Booking.business_id == business_id, Booking.id == booking_id, Customer.tg_id == tg_id, Booking.status == "done", Booking.review_requested_at.is_not(None)))
        row = (await self.session.execute(stmt)).one_or_none()
        return row

    async def summary(self, business_id: int) -> tuple[float | None, int, list[tuple[Review, Customer, Service]]]:
        avg, count = (await self.session.execute(select(func.avg(Review.rating), func.count(Review.id)).where(Review.business_id == business_id))).one()
        stmt = (select(Review, Customer, Service).join(Customer, (Customer.business_id == Review.business_id) & (Customer.id == Review.customer_id))
            .join(Booking, (Booking.business_id == Review.business_id) & (Booking.id == Review.booking_id))
            .join(Service, (Service.business_id == Booking.business_id) & (Service.id == Booking.service_id))
            .where(Review.business_id == business_id).order_by(Review.created_at.desc()).limit(10))
        return float(avg) if avg is not None else None, int(count), list((await self.session.execute(stmt)).all())

    async def owner_id(self, business_id: int) -> int | None:
        return await self.session.scalar(select(Business.owner_tg_id).where(Business.id == business_id))
