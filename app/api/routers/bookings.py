import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import enforce_rate_limit, get_business, get_customer, get_session
from app.api.errors import APIError
from app.api.schemas import BookingResponse, CancelBookingResponse, CreateBookingRequest, MyBookingResponse
from app.db.models import Booking, Business, Customer, Service, Staff
from app.services.booking import BookingConflictError, BookingLimitReachedError, BookingService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/bookings", tags=["bookings"], dependencies=[Depends(enforce_rate_limit)])
CANCELLATION_CUTOFF = timedelta(hours=1)


def _booking_response(booking: Booking, service: Service, staff: Staff, business: Business) -> BookingResponse:
    zone = ZoneInfo(business.timezone)
    return BookingResponse(
        id=booking.id, service=service.name, staff=staff.name,
        start=booking.start_at.astimezone(zone), end=booking.end_at.astimezone(zone),
        price=booking.price, status=booking.status,
    )


@router.post("", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
async def create_booking(
    body: CreateBookingRequest,
    request: Request,
    business: Business = Depends(get_business),
    customer: Customer = Depends(get_customer),
    session: AsyncSession = Depends(get_session),
) -> BookingResponse:
    service = BookingService(session)
    try:
        booking, staff, service_row = await service.create_booking(
            business_id=business.id, customer_id=customer.id,
            service_id=body.service_id, start_at=body.start, staff_id=body.staff_id,
        )
    except BookingConflictError as exc:
        raise APIError("slot_taken", "This time was just booked. Please choose another time", 409) from exc
    except BookingLimitReachedError as exc:
        bot = request.app.state.bot
        try:
            await bot.send_message(business.owner_tg_id, translator(business.language_default)("owner_booking_limit_notice"))
        except Exception:
            logger.exception("Failed to notify owner about API booking quota", extra={"business_id": business.id})
        raise APIError("limit_reached", "This business has reached its booking limit", 403) from exc
    except ValueError as exc:
        if str(exc) == "invalid_selection":
            raise APIError("not_found", "Service or staff member was not found", 404) from exc
        if str(exc) == "slot_taken":
            raise APIError("slot_taken", "This time was just booked. Please choose another time", 409) from exc
        raise

    await session.commit()
    response = _booking_response(booking, service_row, staff, business)
    bot = request.app.state.bot
    await service.notify_booking_created(bot, business, booking, customer, staff, service_row)
    logger.info("Booking created from Mini App", extra={"business_id": business.id, "booking_id": booking.id, "customer_id": customer.id})
    return response


@router.get("/my", response_model=list[MyBookingResponse])
async def my_bookings(
    business: Business = Depends(get_business), customer: Customer = Depends(get_customer),
    session: AsyncSession = Depends(get_session),
) -> list[MyBookingResponse]:
    rows = await BookingService(session).customer_booking_details(business.id, customer.id)
    now = datetime.now(timezone.utc)
    zone = ZoneInfo(business.timezone)
    return [MyBookingResponse(
        id=booking.id, service=service.name, staff=staff.name,
        start=booking.start_at.astimezone(zone), end=booking.end_at.astimezone(zone),
        price=booking.price, status=booking.status,
        can_cancel=booking.start_at >= now + CANCELLATION_CUTOFF,
    ) for booking, service, staff in rows]


@router.post("/{booking_id}/cancel", response_model=CancelBookingResponse)
async def cancel_booking(
    booking_id: int,
    business: Business = Depends(get_business), customer: Customer = Depends(get_customer),
    session: AsyncSession = Depends(get_session),
) -> CancelBookingResponse:
    service = BookingService(session)
    details = await service.customer_booking_detail(business.id, customer.id, booking_id)
    if details is None:
        raise APIError("not_found", "Booking was not found", 404)
    booking, _service, _staff = details
    if booking.start_at < datetime.now(timezone.utc) + CANCELLATION_CUTOFF:
        raise APIError("cancel_too_late", "Booking can no longer be cancelled", 400)
    if not await service.cancel_booking(business.id, customer.id, booking_id):
        raise APIError("not_found", "Booking was not found", 404)
    await session.commit()
    return CancelBookingResponse(id=booking_id, status="cancelled")
