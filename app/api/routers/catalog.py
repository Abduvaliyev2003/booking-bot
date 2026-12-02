from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import enforce_rate_limit, get_business, get_session
from app.api.errors import APIError
from app.api.schemas import ServiceResponse, StaffResponse
from app.db.models import Business
from app.services.booking import BookingService

router = APIRouter(prefix="/api", tags=["catalog"], dependencies=[Depends(enforce_rate_limit)])


@router.get("/services", response_model=list[ServiceResponse])
async def list_services(
    business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> list[ServiceResponse]:
    rows = await BookingService(session).list_services(business.id)
    return [ServiceResponse(id=row.id, name=row.name, price=row.price, duration_min=row.duration_min) for row in rows]


@router.get("/staff", response_model=list[StaffResponse])
async def list_staff(
    service_id: int = Query(gt=0), business: Business = Depends(get_business),
    session: AsyncSession = Depends(get_session),
) -> list[StaffResponse]:
    service = BookingService(session)
    if await service.service(business.id, service_id) is None:
        raise APIError("not_found", "Service was not found", 404)
    rows = await service.list_staff(business.id, service_id)
    return [StaffResponse(id=row.id, name=row.name, photo_url=None) for row in rows]
