import logging
from datetime import time

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import TelegramWebAppUser
from app.api.deps import get_business, get_session, get_user
from app.api.errors import APIError
from app.api.routers.admin.common import audit
from app.api.schemas import DayOffCreate, ScheduleReplaceRequest
from app.db.models import Business
from app.services.catalog import CatalogService

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/staff/{staff_id}/schedule")
async def get_schedule(staff_id: int, business: Business = Depends(get_business), session: AsyncSession = Depends(get_session)) -> dict[str, object]:
    catalog = CatalogService(session)
    if await catalog.staff_member(business.id, staff_id) is None:
        raise APIError("not_found", "Staff member was not found", 404)
    hours = await catalog.schedule(business.id, staff_id)
    days_off = await catalog.days_off(business.id, staff_id)
    return {"hours": [{"weekday": item.weekday, "start_time": item.start_time, "end_time": item.end_time} for item in hours],
            "days_off": [{"id": item.id, "date": item.day, "reason": item.reason} for item in days_off]}


@router.put("/staff/{staff_id}/schedule")
async def replace_schedule(
    staff_id: int, body: ScheduleReplaceRequest, user: TelegramWebAppUser = Depends(get_user),
    business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    sorted_hours = sorted(body.hours, key=lambda row: (row.weekday, row.start_time))
    prior: dict[int, time] = {}
    for row in sorted_hours:
        if row.end_time <= row.start_time or (row.weekday in prior and row.start_time < prior[row.weekday]):
            raise APIError("validation_error", "Working hour ranges must be ordered and must not overlap", 422)
        prior[row.weekday] = row.end_time
    rows = [(row.weekday, row.start_time, row.end_time) for row in sorted_hours]
    if not await CatalogService(session).replace_schedule(business.id, staff_id, rows):
        raise APIError("not_found", "Staff member was not found", 404)
    audit(logger, user.id, business.id, "staff.schedule.replaced", staff_id)
    return {"updated": len(rows)}


@router.post("/staff/{staff_id}/days-off", status_code=201)
async def add_day_off(
    staff_id: int, body: DayOffCreate, user: TelegramWebAppUser = Depends(get_user),
    business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    try:
        created = await CatalogService(session).add_day_off(business.id, staff_id, body.date, body.reason, allow_empty=True)
    except ValueError as exc:
        raise APIError("not_found", "Staff member was not found", 404) from exc
    if not created:
        raise APIError("validation_error", "A day off already exists for this date", 422)
    audit(logger, user.id, business.id, "staff.day_off.created", staff_id)
    return {"date": body.date, "reason": body.reason}


@router.delete("/days-off/{day_off_id}")
async def delete_day_off(
    day_off_id: int, user: TelegramWebAppUser = Depends(get_user), business: Business = Depends(get_business),
    session: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    if not await CatalogService(session).delete_day_off(business.id, day_off_id):
        raise APIError("not_found", "Day off was not found", 404)
    audit(logger, user.id, business.id, "staff.day_off.deleted", day_off_id)
    return {"deleted": True}
