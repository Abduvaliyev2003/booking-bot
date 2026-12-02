from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import enforce_rate_limit, get_business, get_customer, get_session, get_user
from app.api.errors import APIError
from app.api.schemas import MeResponse, UpdateMeRequest
from app.db.models import Business, Customer
from app.services.start import StartService
from app.utils.phone import normalize_uzbek_phone
from app.api.auth import TelegramWebAppUser
from app.repositories.business_user import BusinessUserRepository

router = APIRouter(prefix="/api/me", tags=["me"], dependencies=[Depends(enforce_rate_limit)])


def _response(customer: Customer, user: TelegramWebAppUser, role: str | None) -> MeResponse:
    return MeResponse(id=user.id, name=customer.name, phone=customer.phone or None, language=customer.language,
                      role=role if role in {"owner", "admin"} else "customer")


@router.get("", response_model=MeResponse)
async def get_me(
    user: TelegramWebAppUser = Depends(get_user), customer: Customer = Depends(get_customer),
    _business: Business = Depends(get_business), session: AsyncSession = Depends(get_session),
) -> MeResponse:
    role = await BusinessUserRepository(session).role_for(_business.id, user.id)
    return _response(customer, user, role)


@router.patch("", response_model=MeResponse)
async def patch_me(
    body: UpdateMeRequest,
    user: TelegramWebAppUser = Depends(get_user), business: Business = Depends(get_business),
    customer: Customer = Depends(get_customer), session: AsyncSession = Depends(get_session),
) -> MeResponse:
    if not body.model_fields_set:
        raise APIError("validation_error", "At least one profile field is required", 422)
    phone: str | None = None
    if body.phone is not None:
        try:
            phone = normalize_uzbek_phone(body.phone)
        except ValueError as exc:
            raise APIError("validation_error", "Phone must be a valid Uzbek mobile number", 422) from exc
    updated = await StartService(session).update_customer_profile(
        business.id, customer.tg_id, phone=phone, language=body.language,
    )
    if updated is None or updated.id != customer.id:
        raise APIError("not_found", "Customer was not found", 404)
    role = await BusinessUserRepository(session).role_for(business.id, user.id)
    return _response(updated, user, role)
