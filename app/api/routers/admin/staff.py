import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import TelegramWebAppUser
from app.api.deps import get_business, get_session, get_user
from app.api.errors import APIError
from app.api.routers.admin.common import audit
from app.api.schemas import AdminStaffCreate, AdminStaffPatch
from app.db.models import Business
from app.services.catalog import CatalogService, StaffLimitReachedError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/staff")


async def _response(service: CatalogService, business_id: int, staff_id: int, name: str, is_active: bool) -> dict[str, object]:
    services = await service.staff_services(business_id, staff_id)
    return {"id": staff_id, "name": name, "is_active": is_active, "service_ids": [item.id for item in services]}


@router.get("")
async def list_staff(business: Business = Depends(get_business), session: AsyncSession = Depends(get_session)) -> list[dict[str, object]]:
    catalog = CatalogService(session)
    members = await catalog.list_staff(business.id, include_inactive=True)
    return [await _response(catalog, business.id, member.id, member.name, member.is_active) for member in members]


@router.post("", status_code=201)
async def create_staff(
    body: AdminStaffCreate, user: TelegramWebAppUser = Depends(get_user), business: Business = Depends(get_business),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    catalog = CatalogService(session)
    try:
        member = await catalog.add_staff(business.id, body.name)
        if body.service_ids and await catalog.update_staff(business.id, member.id, service_ids=body.service_ids) is None:
            raise ValueError("invalid_selection")
    except StaffLimitReachedError as exc:
        raise APIError("limit_reached", "The business has reached its staff limit", 403) from exc
    except ValueError as exc:
        if str(exc) == "invalid_staff_name":
            raise APIError("validation_error", "Staff name is invalid", 422) from exc
        raise APIError("not_found", "One or more services were not found in this business", 404) from exc
    audit(logger, user.id, business.id, "staff.created", member.id)
    return await _response(catalog, business.id, member.id, member.name, member.is_active)


@router.patch("/{staff_id}")
async def update_staff(
    staff_id: int, body: AdminStaffPatch, user: TelegramWebAppUser = Depends(get_user),
    business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    if not body.model_fields_set:
        raise APIError("validation_error", "At least one field is required", 422)
    catalog = CatalogService(session)
    try:
        member = await catalog.update_staff(business.id, staff_id, name=body.name, is_active=body.is_active, service_ids=body.service_ids)
    except StaffLimitReachedError as exc:
        raise APIError("limit_reached", "The business has reached its staff limit", 403) from exc
    except ValueError as exc:
        if str(exc) == "invalid_staff_name":
            raise APIError("validation_error", "Staff name is invalid", 422) from exc
        raise APIError("not_found", "One or more services were not found in this business", 404) from exc
    if member is None:
        raise APIError("not_found", "Staff member was not found", 404)
    audit(logger, user.id, business.id, "staff.updated", staff_id)
    return await _response(catalog, business.id, member.id, member.name, member.is_active)
