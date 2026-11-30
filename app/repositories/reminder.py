from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Business, Customer, Reminder, Service, Staff


@dataclass(frozen=True)
class ReminderDelivery:
    reminder: Reminder
    booking: Booking
    business: Business
    customer: Customer
    staff: Staff
    service: Service


class ReminderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def active_business_ids(self) -> list[int]:
        query = select(Business.id).where(Business.status == "active").order_by(Business.id)
        return list((await self.session.scalars(query)).all())

    async def due_for_business(self, business_id: int, now: datetime, limit: int = 100) -> list[Reminder]:
        query = select(Reminder).join(Booking, Booking.id == Reminder.booking_id).where(
            Booking.business_id == business_id,
            Reminder.sent.is_(False),
            Reminder.send_at <= now,
        ).order_by(Reminder.send_at, Reminder.id).limit(limit).with_for_update(skip_locked=True, of=Reminder)
        return list((await self.session.scalars(query)).all())

    async def delivery(self, business_id: int, reminder_id: int) -> ReminderDelivery | None:
        query = select(Reminder, Booking, Business, Customer, Staff, Service).join(
            Booking, Booking.id == Reminder.booking_id,
        ).join(Business, Business.id == Booking.business_id).join(
            Customer, (Customer.id == Booking.customer_id) & (Customer.business_id == business_id),
        ).join(Staff, (Staff.id == Booking.staff_id) & (Staff.business_id == business_id)).join(
            Service, (Service.id == Booking.service_id) & (Service.business_id == business_id),
        ).where(
            Booking.business_id == business_id,
            Reminder.id == reminder_id,
            Reminder.sent.is_(False),
        )
        row = (await self.session.execute(query)).first()
        return ReminderDelivery(*row) if row else None

    async def mark_sent(self, business_id: int, reminder_id: int) -> None:
        query = update(Reminder).where(
            Reminder.id == reminder_id,
            Reminder.booking_id.in_(select(Booking.id).where(Booking.business_id == business_id)),
        ).values(sent=True)
        await self.session.execute(query)

    async def deactivate_customer(self, business_id: int, customer_id: int) -> None:
        await self.session.execute(update(Customer).where(
            Customer.business_id == business_id, Customer.id == customer_id,
        ).values(is_active=False))

    async def cancel_pending_for_booking(self, business_id: int, booking_id: int) -> int:
        booking_ids = select(Booking.id).where(Booking.business_id == business_id, Booking.id == booking_id)
        result = await self.session.execute(delete(Reminder).where(
            Reminder.booking_id.in_(booking_ids), Reminder.sent.is_(False),
        ))
        return int(result.rowcount or 0)
