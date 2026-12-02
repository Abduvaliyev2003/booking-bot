import logging
from datetime import date
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import TelegramWebAppUser
from app.api.deps import get_business, get_session, get_user
from app.api.errors import APIError
from app.api.routers.admin.common import audit, local_range, page_values
from app.api.schemas import AdminBookingStatusRequest
from app.db.models import Business
from app.repositories.admin import AdminRepository
from app.services.booking import BookingService
from app.utils.i18n import translator

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/bookings")


@router.get("")
async def list_bookings(
    date_from: date, date_to: date, staff_id: int | None = Query(default=None, gt=0),
    status: str | None = Query(default=None, pattern="^(pending|confirmed|cancelled|done|no_show)$"),
    page: int = Query(default=1), page_size: int = Query(default=20),
    business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    offset, limit = page_values(page, page_size)
    start, end = local_range(date_from, date_to, business.timezone)
    if staff_id is not None and await BookingService(session).staff(business.id, staff_id) is None:
        raise APIError("not_found", "Staff member was not found", 404)
    rows, total = await AdminRepository(session).bookings(business.id, start, end, staff_id=staff_id, status=status, offset=offset, limit=limit)
    zone = ZoneInfo(business.timezone)
    items = [{"id": booking.id, "customer": {"id": customer.id, "name": customer.name, "phone": customer.phone or None},
              "service": service.name, "staff": staff.name, "start": booking.start_at.astimezone(zone),
              "end": booking.end_at.astimezone(zone), "price": booking.price, "status": booking.status}
             for booking, customer, service, staff in rows]
    return {"items": items, "total": total}


@router.post("/{booking_id}/status")
async def change_status(
    booking_id: int, body: AdminBookingStatusRequest, request: Request,
    user: TelegramWebAppUser = Depends(get_user), business: Business = Depends(get_business),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    service = BookingService(session)
    updated = await service.transition_booking_status(business.id, booking_id, body.status)
    if updated is None:
        raise APIError("validation_error", "Booking was not found or this status transition is not allowed", 422)
    booking, customer, item, _member = updated
    await session.commit()
    audit(logger, user.id, business.id, f"booking.status.{body.status}", booking_id)
    if body.status == "cancelled":
        language = customer.language if customer.language in {"uz", "ru"} else "uz"
        try:
            await request.app.state.bot.send_message(customer.tg_id, translator(language)("admin_cancelled_booking_notice", service=item.name))
        except Exception:
            logger.exception("Could not notify customer about admin cancellation", extra={"business_id": business.id, "booking_id": booking_id, "customer_id": customer.id})
    return {"id": booking_id, "status": booking.status}
