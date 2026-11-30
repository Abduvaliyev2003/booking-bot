from typing import cast

from aiogram import Bot

from app.db.session import SessionFactory
from app.repositories.reminder import ReminderRepository
from app.repositories.review import ReviewRepository
from app.repositories.broadcast import BroadcastRepository
from app.services.reminders import RateLimiter, RedisSendRateLimiter, ReminderService
from app.services.reviews import ReviewService
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from datetime import datetime, timezone
import asyncio
import logging
from sqlalchemy import select
from app.db.models import Business

logger = logging.getLogger(__name__)


async def _send_with_retry(bot: Bot, method: str, limiter: RateLimiter | None, *args: object, **kwargs: object) -> None:
    sender = getattr(bot, method)
    while True:
        if limiter:
            await limiter.acquire()
        try:
            await sender(*args, **kwargs)
            return
        except TelegramRetryAfter as exc:
            await asyncio.sleep(float(exc.retry_after))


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


async def send_due_reviews(ctx: dict[str, object]) -> int:
    bot = ctx.get("bot")
    if not isinstance(bot, Bot):
        raise TypeError("worker context has no Bot")
    redis = ctx.get("redis")
    limiter: RateLimiter | None = RedisSendRateLimiter(redis, messages_per_second=20, key="booking-bot:review-send-rate") if hasattr(redis, "eval") else None
    async with SessionFactory() as session:
        return await ReviewService(ReviewRepository(session), rate_limiter=limiter).send_due_requests(bot)


async def send_broadcast(ctx: dict[str, object], business_id: int, broadcast_id: int) -> int:
    bot = ctx.get("bot")
    if not isinstance(bot, Bot):
        raise TypeError("worker context has no Bot")
    redis = ctx.get("redis")
    limiter: RateLimiter | None = RedisSendRateLimiter(redis, messages_per_second=20, key="booking-bot:broadcast-send-rate") if hasattr(redis, "eval") else None
    delivered = failed = 0
    while True:
        async with SessionFactory() as session:
            repo = BroadcastRepository(session)
            broadcast = await repo.broadcast(business_id, broadcast_id)
            if broadcast is None or broadcast.status == "sent":
                return delivered
            rows = await repo.pending_recipients(business_id, broadcast_id, limit=50)
            if not rows:
                await repo.progress(business_id, broadcast_id, 0, 0, datetime.now(timezone.utc))
                await session.commit()
                try:
                    owner_id = await session.scalar(select(Business.owner_tg_id).where(Business.id == business_id))
                    await session.refresh(broadcast)
                    if owner_id:
                        from app.utils.i18n import translator
                        await bot.send_message(owner_id, translator(broadcast.language)("broadcast_report", delivered=broadcast.delivered_count, failed=broadcast.failed_count))
                except Exception:
                    logger.exception("Could not send broadcast completion report", extra={"business_id": business_id, "broadcast_id": broadcast_id})
                return delivered
            for recipient, customer in rows:
                batch_delivered = batch_failed = 0
                try:
                    if broadcast.photo_file_id:
                        caption = broadcast.message if len(broadcast.message) <= 1024 else None
                        await _send_with_retry(bot, "send_photo", limiter, customer.tg_id, broadcast.photo_file_id, caption=caption)
                        if broadcast.message and caption is None:
                            await _send_with_retry(bot, "send_message", limiter, customer.tg_id, broadcast.message)
                    else:
                        await _send_with_retry(bot, "send_message", limiter, customer.tg_id, broadcast.message)
                    await repo.recipient_status(business_id, recipient.id, "sent", datetime.now(timezone.utc))
                    delivered += 1
                    batch_delivered += 1
                except TelegramForbiddenError:
                    await repo.deactivate_customer(business_id, customer.id)
                    await repo.recipient_status(business_id, recipient.id, "skipped")
                    failed += 1
                    batch_failed += 1
                except TelegramAPIError:
                    logger.exception("Broadcast delivery failed", extra={"business_id": business_id, "broadcast_id": broadcast_id, "customer_id": customer.id})
                    await repo.recipient_status(business_id, recipient.id, "failed")
                    failed += 1
                    batch_failed += 1
                if batch_delivered or batch_failed:
                    await repo.progress(business_id, broadcast_id, batch_delivered, batch_failed)
            await session.commit()


async def dispatch_pending_broadcasts(ctx: dict[str, object]) -> int:
    redis = ctx.get("redis")
    if not hasattr(redis, "enqueue_job"):
        return 0
    enqueued = 0
    async with SessionFactory() as session:
        rows = await BroadcastRepository(session).pending_broadcasts()
    for business_id, broadcast_id in rows:
        job = await redis.enqueue_job("send_broadcast", business_id, broadcast_id, _job_id=f"broadcast:{business_id}:{broadcast_id}")
        if job is not None:
            enqueued += 1
    return enqueued
    
