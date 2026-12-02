from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis
from sqlalchemy import text

from app.api.errors import APIError, register_error_handlers
from app.api.routers import bookings, business, catalog, me, slots
from app.api.routers.admin import router as admin_router
from app.config import get_settings
from app.db.session import SessionFactory, engine

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    from aiogram import Bot

    settings = get_settings()
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    bot = Bot(token=settings.bot_token.get_secret_value())
    application.state.redis = redis
    application.state.bot = bot
    try:
        yield
    finally:
        await bot.session.close()
        await redis.aclose()
        await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title="Booking Mini App API", version="1.0.0", lifespan=lifespan)
    if settings.frontend_origin:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=[settings.frontend_origin.rstrip("/")],
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "X-Business-Slug", "Content-Type"],
        )
    register_error_handlers(application)
    application.include_router(business.router)
    application.include_router(catalog.router)
    application.include_router(slots.router)
    application.include_router(bookings.router)
    application.include_router(me.router)
    application.include_router(admin_router)

    @application.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        try:
            async with SessionFactory() as session:
                await session.execute(text("SELECT 1"))
            await application.state.redis.ping()
        except Exception as exc:
            logger.exception("Mini App API health check failed")
            raise APIError("unhealthy", "Database or Redis is unavailable", 503) from exc
        return {"status": "ok"}

    return application


app = create_app()
