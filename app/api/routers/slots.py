from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import enforce_rate_limit, get_business, get_session
from app.api.errors import APIError
from app.api.schemas import AvailableDatesResponse, SlotResponse, SlotsResponse
from app.db.models import Business
from app.services.booking import BookingService, BOOKING_HORIZON_DAYS

router = APIRouter(prefix="/api", tags=["slots"], dependencies=[Depends(enforce_rate_limit)])


async def _validate_selection(session: AsyncSession, business_id: int, service_id: int, staff_id: int | None) -> None:
    service = BookingService(session)
    if await service.service(business_id, service_id) is None:
        raise APIError("not_found", "Service was not found", 404)
    if staff_id is not None and await service.staff(business_id, staff_id, service_id) is None:
        raise APIError("not_found", "Staff member was not found", 404)


@router.get("/available-dates", response_model=AvailableDatesResponse)
async def available_dates(
    service_id: int = Query(gt=0), staff_id: int | None = Query(default=None, gt=0),
    business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> AvailableDatesResponse:
    await _validate_selection(session, business.id, service_id, staff_id)
    today = datetime.now(ZoneInfo(business.timezone)).date()
    service = BookingService(session)
    dates: list[date] = []
    for offset in range(BOOKING_HORIZON_DAYS):
        day = today + timedelta(days=offset)
        if await service.available_slots(business.id, service_id, day, staff_id=staff_id):
            dates.append(day)
    return AvailableDatesResponse(dates=dates)


@router.get("/slots", response_model=SlotsResponse)
async def slots(
    service_id: int = Query(gt=0), date: date = Query(...),
    staff_id: int | None = Query(default=None, gt=0),
    business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> SlotsResponse:
    await _validate_selection(session, business.id, service_id, staff_id)
    rows = await BookingService(session).available_slots(business.id, service_id, date, staff_id=staff_id)
    zone = ZoneInfo(business.timezone)
    return SlotsResponse(slots=[SlotResponse(start=start.astimezone(zone), staff_id=staff.id) for start, staff in rows])
