from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.repositories.review import ReviewRepository
from app.utils.i18n import Translator

router = Router(name="admin_reviews")


@router.message(Command("reviews"), IsBusinessAdmin())
@router.message(LocalizedText("admin_reviews"), IsBusinessAdmin())
async def reviews(message: Message, business: Business, session: AsyncSession, t: Translator) -> None:
    average, count, rows = await ReviewRepository(session).summary(business.id)
    lines = [t("reviews_summary", average=f"{average:.1f}" if average is not None else "—", count=count)]
    for review, customer, service in rows:
        lines.append(t("review_admin_row", rating=review.rating, name=customer.name[:80], service=service.name[:80], comment=(review.comment or "—")[:250]))
    await message.answer("\n\n".join(lines))
