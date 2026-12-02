from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_business, get_session
from app.api.errors import APIError
from app.api.schemas import AdminBillingResponse, AdminPlanSummary
from app.db.models import Business
from app.services.billing import BillingError, BillingService

router = APIRouter(prefix="/billing")


@router.get("", response_model=AdminBillingResponse)
async def get_billing(business: Business = Depends(get_business), session: AsyncSession = Depends(get_session)) -> AdminBillingResponse:
    try:
        data = await BillingService(session).overview(business.id)
    except BillingError as exc:
        raise APIError("not_found", "Business billing information was not found", 404) from exc
    plan = data["plan"]
    subscription = data["subscription"]
    if plan is None:
        raise APIError("not_found", "Business plan was not found", 404)
    return AdminBillingResponse(
        plan=AdminPlanSummary(id=plan.id, name=plan.name),
        ends_at=subscription.ends_at.astimezone(ZoneInfo(business.timezone)) if subscription and subscription.ends_at else None,
        usage={"bookings": int(data["bookings"]), "staff": int(data["staff"]), "broadcasts": int(data["broadcasts"])},
        limits={"bookings": plan.max_bookings, "staff": plan.max_staff, "broadcasts": plan.max_broadcasts},
    )
