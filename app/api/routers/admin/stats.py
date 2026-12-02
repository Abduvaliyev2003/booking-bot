from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_business, get_session
from app.api.routers.admin.common import local_range
from app.db.models import Business
from app.repositories.admin import AdminRepository

router = APIRouter(prefix="/stats")
REVENUE_STATUSES = ("done",)


@router.get("")
async def get_stats(
    date_from: date, date_to: date, business: Business = Depends(get_business),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    start, end = local_range(date_from, date_to, business.timezone)
    return await AdminRepository(session).stats(business.id, start, end, business.timezone, REVENUE_STATUSES)
