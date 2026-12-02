import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import TelegramWebAppUser
from app.api.deps import get_business, get_session, get_user
from app.api.errors import APIError
from app.api.routers.admin.common import audit
from app.api.schemas import AdminServiceCreate, AdminServicePatch
from app.db.models import Business
from app.services.catalog import CatalogService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/services")


@router.get("")
async def list_services(business: Business = Depends(get_business), session: AsyncSession = Depends(get_session)) -> list[dict[str, object]]:
    rows = await CatalogService(session).list_services(business.id, include_inactive=True)
    return [{"id": row.id, "name": row.name, "price": row.price, "duration_min": row.duration_min, "is_active": row.is_active} for row in rows]


@router.post("", status_code=201)
async def create_service(
    body: AdminServiceCreate, user: TelegramWebAppUser = Depends(get_user),
    business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    try:
        row = await CatalogService(session).add_service(business.id, body.name, body.price, body.duration_min)
    except ValueError as exc:
        raise APIError("validation_error", "Service price must be positive and duration a positive multiple of five", 422) from exc
    audit(logger, user.id, business.id, "service.created", row.id)
    return {"id": row.id, "name": row.name, "price": row.price, "duration_min": row.duration_min, "is_active": row.is_active}


@router.patch("/{service_id}")
async def update_service(
    service_id: int, body: AdminServicePatch,
    user: TelegramWebAppUser = Depends(get_user), business: Business = Depends(get_business),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    if not body.model_fields_set:
        raise APIError("validation_error", "At least one field is required", 422)
    service = CatalogService(session)
    try:
        row = await service.update_service(business.id, service_id, name=body.name, price=body.price,
                                           duration_min=body.duration_min, is_active=body.is_active, include_inactive=True)
    except ValueError as exc:
        raise APIError("validation_error", "Service values are invalid", 422) from exc
    if row is None:
        raise APIError("not_found", "Service was not found", 404)
    audit(logger, user.id, business.id, "service.updated", service_id)
    return {"id": row.id, "name": row.name, "price": row.price, "duration_min": row.duration_min, "is_active": row.is_active}
