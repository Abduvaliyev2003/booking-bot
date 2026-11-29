from app.db.models import Booking
from app.services.booking import BookingService


async def enqueue_reminders(service: BookingService, business_id: int, booking: Booking) -> None:
    await service.add_reminders(business_id, booking)


