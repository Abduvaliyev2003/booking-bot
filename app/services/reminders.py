import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter

from app.keyboards.customer import reminder_cancel_keyboard
from app.repositories.reminder import ReminderDelivery, ReminderRepository

logger = logging.getLogger(__name__)
_LOCALE_DIR = Path(__file__).resolve().parents[1] / "locales"
LOCALES: dict[str, dict[str, str]] = {
    lang: json.loads((_LOCALE_DIR / f"{lang}.json").read_text(encoding="utf-8"))
    for lang in ("uz", "ru")
}


class RateLimiter(Protocol):
    async def acquire(self) -> None: ...


class SendRateLimiter:
    """Process-wide spacing for Telegram sends (25 messages/second by default)."""

    def __init__(self, messages_per_second: float = 25.0) -> None:
        if messages_per_second <= 0:
            raise ValueError("messages_per_second must be positive")
        self._interval = 1.0 / messages_per_second
        self._lock = asyncio.Lock()
        self._next_send = 0.0

    async def acquire(self) -> None:
        loop = asyncio.get_running_loop()
        async with self._lock:
            now = loop.time()
            delay = self._next_send - now
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_send = max(now, self._next_send) + self._interval


class RedisSendRateLimiter:
    """Distributed token bucket shared by all arq worker processes."""

    _SCRIPT = """
local now = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local rate = tonumber(ARGV[3])
local state = redis.call('HMGET', KEYS[1], 'tokens', 'updated')
local tokens = tonumber(state[1]) or capacity
local updated = tonumber(state[2]) or now
tokens = math.min(capacity, tokens + math.max(0, now - updated) * rate)
local wait_ms = 0
if tokens >= 1 then
  tokens = tokens - 1
else
  wait_ms = (1 - tokens) / rate
end
redis.call('HMSET', KEYS[1], 'tokens', tokens, 'updated', now)
redis.call('PEXPIRE', KEYS[1], 3000)
return wait_ms
"""

    def __init__(self, redis: Any, *, messages_per_second: float = 25.0, key: str = "booking-bot:telegram-send-rate") -> None:
        self.redis = redis
        self._rate_per_ms = messages_per_second / 1000
        self._capacity = max(1, int(messages_per_second))
        self._key = key

    async def acquire(self) -> None:
        import time

        while True:
            wait_ms = await self.redis.eval(
                self._SCRIPT, 1, self._key,
                int(time.time() * 1000), self._capacity, self._rate_per_ms,
            )
            if float(wait_ms) <= 0:
                return
            await asyncio.sleep(float(wait_ms) / 1000)


class ReminderService:
    def __init__(self, repository: ReminderRepository, rate_limiter: RateLimiter | None = None) -> None:
        self.repo = repository
        self.rate_limiter = rate_limiter or SendRateLimiter()

    async def run_due(self, bot: Bot, *, now: datetime | None = None, batch_size: int = 100) -> int:
        """Deliver locked due reminders and return the count marked complete."""
        current = now or datetime.now(timezone.utc)
        completed = 0
        for business_id in await self.repo.active_business_ids():
            reminders = await self.repo.due_for_business(business_id, current, limit=batch_size)
            for reminder in reminders:
                delivery = await self.repo.delivery(business_id, reminder.id)
                if delivery is None:
                    await self.repo.mark_sent(business_id, reminder.id)
                    completed += 1
                    continue
                outcome = await self._deliver_one(bot, business_id, delivery, current)
                if outcome:
                    completed += 1
            # Release SKIP LOCKED rows once each business batch has been handled.
            await self.repo.session.commit()
        return completed

    async def _deliver_one(self, bot: Bot, business_id: int, delivery: ReminderDelivery, now: datetime) -> bool:
        reminder, booking, business, customer, staff, service = (
            delivery.reminder, delivery.booking, delivery.business,
            delivery.customer, delivery.staff, delivery.service,
        )
        if business.status != "active" or booking.status != "confirmed" or booking.start_at <= now or not customer.is_active:
            await self.repo.mark_sent(business_id, reminder.id)
            return True

        language = customer.language if customer.language in LOCALES else "uz"
        local = booking.start_at.astimezone(ZoneInfo(business.timezone))
        text = LOCALES[language]["reminder_detail"].format(
            business=business.name,
            service=service.name,
            staff=staff.name,
            when=local.strftime("%d.%m.%Y %H:%M"),
            phone=business.phone,
        )
        markup = reminder_cancel_keyboard(business.id, booking.id, LOCALES[language]["booking_cancel"])
        while True:
            await self.rate_limiter.acquire()
            try:
                await bot.send_message(customer.tg_id, text, reply_markup=markup)
            except TelegramRetryAfter as exc:
                delay = float(exc.retry_after)
                logger.warning(
                    "Telegram flood limit hit; retrying reminder",
                    extra={"business_id": business_id, "reminder_id": reminder.id, "retry_after": delay},
                )
                await asyncio.sleep(delay)
                continue
            except TelegramForbiddenError:
                await self.repo.deactivate_customer(business_id, customer.id)
                await self.repo.mark_sent(business_id, reminder.id)
                logger.info(
                    "Customer blocked the bot; reminders disabled",
                    extra={"business_id": business_id, "customer_id": customer.id, "reminder_id": reminder.id},
                )
                return True
            except TelegramAPIError:
                logger.exception(
                    "Telegram rejected reminder delivery; it will be retried",
                    extra={"business_id": business_id, "reminder_id": reminder.id, "customer_id": customer.id},
                )
                return False
            except Exception:
                logger.exception(
                    "Unexpected reminder delivery error",
                    extra={"business_id": business_id, "reminder_id": reminder.id, "customer_id": customer.id},
                )
                return False
            await self.repo.mark_sent(business_id, reminder.id)
            return True
