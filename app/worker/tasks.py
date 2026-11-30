from typing import cast

from aiogram import Bot

from app.db.session import SessionFactory
from app.repositories.reminder import ReminderRepository
from app.services.reminders import RateLimiter, RedisSendRateLimiter, ReminderService


async def send_due_reminders(ctx: dict[str, object]) -> int:
    bot = ctx["bot"]
    limiter = ctx["rate_limiter"]
    redis = ctx.get("redis")
    if not isinstance(bot, Bot):
        raise TypeError("worker context has no Bot")
    if hasattr(redis, "eval"):
        rate_limiter: RateLimiter | None = RedisSendRateLimiter(redis)
    elif hasattr(limiter, "acquire"):
        rate_limiter = cast(RateLimiter, limiter)
    else:
        rate_limiter = None
    async with SessionFactory() as session:
        service = ReminderService(
            ReminderRepository(session),
            rate_limiter=rate_limiter,
        )
        return await service.run_due(bot)
