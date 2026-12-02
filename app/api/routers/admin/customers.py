from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_business, get_session
from app.api.errors import APIError
from app.api.routers.admin.common import page_values
from app.db.models import Business
from app.repositories.admin import AdminRepository
from app.services.booking import BookingService

router = APIRouter(prefix="/customers")


@router.get("")
async def list_customers(
    q: str | None = Query(default=None, max_length=200), page: int = Query(default=1), page_size: int = Query(default=20),
    business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    offset, limit = page_values(page, page_size)
    rows, total = await AdminRepository(session).customers(business.id, q, offset=offset, limit=limit)
    zone = ZoneInfo(business.timezone)
    return {"items": [{"id": customer.id, "name": customer.name, "phone": customer.phone or None, "visits": visits,
                       "no_shows": no_shows, "last_visit": last_visit.astimezone(zone) if last_visit else None}
                      for customer, visits, no_shows, last_visit in rows], "total": total}


@router.get("/{customer_id}")
async def customer_detail(
    customer_id: int, business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    result = await BookingService(session).customer_profile(business.id, customer_id)
    if result is None:
        raise APIError("not_found", "Customer was not found", 404)
    customer, history, _visits, _no_shows = result
    metrics = await AdminRepository(session).customer_metrics(business.id, customer_id)
    if metrics is None:
        raise APIError("not_found", "Customer was not found", 404)
    visits, no_shows, last_visit = metrics
    zone = ZoneInfo(business.timezone)
    return {"id": customer.id, "name": customer.name, "phone": customer.phone or None, "visits": visits,
            "no_shows": no_shows, "last_visit": last_visit.astimezone(zone) if last_visit else None,
            "bookings": [{"id": booking.id, "service": service.name, "staff": staff.name,
                          "start": booking.start_at.astimezone(zone), "end": booking.end_at.astimezone(zone),
                          "price": booking.price, "status": booking.status}
                         for booking, service, staff in history]}
