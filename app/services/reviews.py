import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

from app.keyboards.customer import review_rating_keyboard
from app.repositories.review import ReviewRepository
from app.db.models import Business, Customer, Review, Service
from app.services.reminders import RateLimiter, SendRateLimiter
from app.utils.i18n import translator

logger = logging.getLogger(__name__)


class ReviewService:
    def __init__(self, repository: ReviewRepository, rate_limiter: RateLimiter | None = None) -> None:
        self.repo = repository
        self.rate_limiter = rate_limiter or SendRateLimiter(messages_per_second=20)

    async def send_due_requests(self, bot: Bot, *, now: datetime | None = None, limit: int = 100) -> int:
        current = now or datetime.now(timezone.utc)
        delivered = 0
        rows = await self.repo.due_requests(current, limit)
        for booking, business, customer, service, staff in rows:
            language = customer.language if customer.language in {"uz", "ru"} else "uz"
            local = booking.start_at.astimezone(ZoneInfo(business.timezone)).strftime("%d.%m.%Y %H:%M")
            t = translator(language)
            try:
                await self.rate_limiter.acquire()
                await bot.send_message(customer.tg_id, t("review_request", business=business.name, service=service.name, staff=staff.name, when=local), reply_markup=review_rating_keyboard(business.id, booking.id, t))
            except TelegramForbiddenError:
                customer.is_active = False
                logger.info("Customer blocked bot; review request skipped", extra={"business_id": business.id, "customer_id": customer.id, "booking_id": booking.id})
            except TelegramRetryAfter as exc:
                logger.warning("Review request throttled", extra={"business_id": business.id, "booking_id": booking.id, "retry_after": exc.retry_after})
                continue
            except Exception:
                logger.exception("Could not send review request", extra={"business_id": business.id, "booking_id": booking.id})
                continue
            await self.repo.mark_requested(business.id, booking.id, current)
            delivered += 1
        await self.repo.session.commit()
        return delivered

    async def create(self, *, business_id: int, booking_id: int, tg_id: int, rating: int, comment: str | None = None) -> tuple[Review, Business, Customer, Service]:
        if rating not in range(1, 6):
            raise ValueError("invalid_rating")
        clean_comment = (comment or "").strip()
        if len(clean_comment) > 1000:
            raise ValueError("comment_too_long")
        target = await self.repo.booking_for_customer(business_id, booking_id, tg_id)
        if target is None:
            raise ValueError("review_not_allowed")
        booking, business, customer, service = target
        review = await self.repo.save(business_id=business_id, booking_id=booking_id, customer_id=customer.id, rating=rating, comment=clean_comment or None)
        if review is None:
            raise ValueError("review_already_exists")
        return review, business, customer, service
