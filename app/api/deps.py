from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator

from fastapi import Depends, Header, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import InvalidInitData, TelegramWebAppUser, validate_init_data
from app.api.errors import APIError
from app.config import get_settings
from app.db.models import Business, Customer
from app.db.session import SessionFactory
from app.repositories.business import BusinessRepository
from app.repositories.business_user import BusinessUserRepository
from app.services.start import StartService

logger = logging.getLogger(__name__)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_user(authorization: str | None = Header(default=None)) -> TelegramWebAppUser:
    if authorization is None or not authorization.startswith("tma "):
        raise APIError("unauthorized", "Valid Telegram Mini App authorization is required", 401)
    settings = get_settings()
    try:
        return validate_init_data(authorization[4:], settings.bot_token.get_secret_value())
    except InvalidInitData as exc:
        logger.info("Rejected invalid Telegram initData", extra={"reason": str(exc)})
        raise APIError("unauthorized", "Telegram authorization is invalid or expired", 401) from exc


async def get_business(
    x_business_slug: str | None = Header(default=None, alias="X-Business-Slug"),
    session: AsyncSession = Depends(get_session),
) -> Business:
    if not x_business_slug:
        raise APIError("not_found", "Business was not found", 404)
    business = await BusinessRepository(session).get_by_slug(x_business_slug)
    if business is None:
        raise APIError("not_found", "Business was not found", 404)
    if business.status == "blocked":
        raise APIError("business_blocked", "This business is currently unavailable", 403)
    return business


async def get_customer(
    user: TelegramWebAppUser = Depends(get_user),
    business: Business = Depends(get_business),
    session: AsyncSession = Depends(get_session),
) -> Customer:
    language = user.language_code if user.language_code in {"uz", "ru"} else "uz"
    return await StartService(session).ensure_mini_app_customer(
        business_id=business.id,
        tg_id=user.id,
        name=" ".join(part for part in (user.first_name, user.last_name) if part)[:200],
        language=language,
    )


async def require_admin(
    user: TelegramWebAppUser = Depends(get_user),
    business: Business = Depends(get_business),
    session: AsyncSession = Depends(get_session),
) -> str:
    role = await BusinessUserRepository(session).role_for(business.id, user.id)
    if role not in {"owner", "admin"}:
        raise APIError("forbidden", "Business administrator access is required", 403)
    return role


async def enforce_rate_limit(
    request: Request,
    user: TelegramWebAppUser = Depends(get_user),
) -> None:
    redis: Redis = request.app.state.redis
    window = int(time.time() // 60)
    general_key = f"api:rate:{user.id}:{window}:general"
    general_count = await redis.incr(general_key)
    if general_count == 1:
        await redis.expire(general_key, 70)
    if general_count > 60:
        raise APIError("rate_limited", "Too many requests; please try again shortly", 429)
    if request.method == "POST" and request.url.path == "/api/bookings":
        booking_key = f"api:rate:{user.id}:{window}:booking"
        booking_count = await redis.incr(booking_key)
        if booking_count == 1:
            await redis.expire(booking_key, 70)
        if booking_count > 8:
            raise APIError("rate_limited", "Too many booking attempts; please try again shortly", 429)
