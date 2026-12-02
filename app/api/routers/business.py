from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import enforce_rate_limit, get_business, get_session
from app.api.schemas import BusinessResponse
from app.db.models import Business

router = APIRouter(prefix="/api", tags=["business"], dependencies=[Depends(enforce_rate_limit)])


@router.get("/business", response_model=BusinessResponse)
async def read_business(
    business: Business = Depends(get_business),
    _session: AsyncSession = Depends(get_session),
) -> BusinessResponse:
    return BusinessResponse(
        id=business.id, name=business.name, phone=business.phone,
        address=business.address, timezone=business.timezone,
        language_default=business.language_default,
    )
