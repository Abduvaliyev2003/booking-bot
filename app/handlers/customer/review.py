import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.keyboards.customer import ReviewCallback, review_comment_keyboard
from app.repositories.review import ReviewRepository
from app.services.reviews import ReviewService
from app.states.review import ReviewFlow
from app.utils.i18n import Translator, translator

router = Router(name="customer_reviews")
logger = logging.getLogger(__name__)


@router.callback_query(ReviewCallback.filter(F.action.in_({"rate", "skip"})))
async def rating(callback: CallbackQuery, callback_data: ReviewCallback, business: Business | None, state: FSMContext, session: AsyncSession, t: Translator) -> None:
    if business is None or business.id != callback_data.business_id:
        await callback.answer(t("review_not_available"), show_alert=True)
        return
    service = ReviewService(ReviewRepository(session))
    try:
        if callback_data.action == "skip":
            saved = await state.get_data()
            if (
                callback_data.rating > 3
                or await state.get_state() != ReviewFlow.comment.state
                or saved.get("review_business_id") != business.id
                or saved.get("review_booking_id") != callback_data.booking_id
                or saved.get("review_rating") != callback_data.rating
            ):
                await callback.answer(t("review_not_available"), show_alert=True)
                return
            review, _business, _customer, _item = await service.create(business_id=business.id, booking_id=callback_data.booking_id, tg_id=callback.from_user.id, rating=callback_data.rating)
            await session.commit()
            await callback.message.answer(t("review_thanks", rating=review.rating))
            owner_id = await ReviewRepository(session).owner_id(business.id)
            if owner_id:
                try:
                    await callback.bot.send_message(owner_id, t("review_low_notice", rating=review.rating, comment="—"))
                except Exception:
                    logger.exception("Could not notify owner about low rating", extra={"business_id": business.id, "review_id": review.id})
            await callback.answer()
            return
        if callback_data.rating <= 3:
            await state.update_data(review_business_id=business.id, review_booking_id=callback_data.booking_id, review_rating=callback_data.rating)
            await state.set_state(ReviewFlow.comment)
            await callback.message.answer(t("review_comment_prompt"), reply_markup=review_comment_keyboard(business.id, callback_data.booking_id, callback_data.rating, t))
            await callback.answer()
            return
        review, _business, _customer, _item = await service.create(business_id=business.id, booking_id=callback_data.booking_id, tg_id=callback.from_user.id, rating=callback_data.rating)
        await session.commit()
        await callback.message.answer(t("review_thanks", rating=review.rating))
    except ValueError as exc:
        await callback.answer(t("review_already_exists" if str(exc) == "review_already_exists" else "review_not_available"), show_alert=True)
        return
    await callback.answer()


@router.message(ReviewFlow.comment, F.text)
async def comment(message: Message, state: FSMContext, session: AsyncSession, t: Translator, bot) -> None:
    value = (message.text or "").strip()
    if len(value) > 1000:
        await message.answer(t("review_comment_too_long"))
        return
    data = await state.get_data()
    service = ReviewService(ReviewRepository(session))
    try:
        review, business, _customer, _item = await service.create(
            business_id=int(data["review_business_id"]), booking_id=int(data["review_booking_id"]),
            tg_id=message.from_user.id, rating=int(data["review_rating"]), comment=value,
        )
        await session.commit()
    except ValueError:
        await state.clear()
        await message.answer(t("review_not_available"))
        return
    await state.clear()
    await message.answer(t("review_thanks", rating=review.rating))
    if review.rating <= 3:
        language = "uz"
        if business.owner_tg_id:
            try:
                await bot.send_message(business.owner_tg_id, translator(language)("review_low_notice", rating=review.rating, comment=value or "—"))
            except Exception:
                logger.exception("Could not notify business owner about low review", extra={"business_id": business.id, "review_id": review.id})


@router.message(F.text == "/delete_my_data")
async def delete_my_data(message: Message, business: Business | None, session: AsyncSession, t: Translator) -> None:
    if business is None:
        await message.answer(t("customer_data_no_business"))
        return
    from app.repositories.customer import CustomerRepository
    changed = await CustomerRepository(session).anonymize(business.id, message.from_user.id)
    await session.commit()
    await message.answer(t("customer_data_deleted" if changed else "customer_data_missing"))
