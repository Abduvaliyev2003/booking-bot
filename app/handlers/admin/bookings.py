import logging

from aiogram import Bot, Router
from aiogram.types import CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.filters.roles import IsBusinessAdmin
from app.keyboards.admin import AdminBookingCallback
from app.services.booking import BookingService
from app.utils.i18n import Translator, translator
from app.handlers.admin.today import render_booking_page

router = Router(name="admin_bookings")
logger = logging.getLogger(__name__)


@router.callback_query(AdminBookingCallback.filter(), IsBusinessAdmin())
async def booking_action(
    callback: CallbackQuery,
    callback_data: AdminBookingCallback,
    business: Business,
    session: AsyncSession,
    bot: Bot,
    t: Translator,
) -> None:
    service = BookingService(session)
    active_staff = await service.active_staff(business.id)
    if callback_data.staff_id and callback_data.staff_id not in {member.id for member in active_staff}:
        await callback.answer(t("admin_item_missing"), show_alert=True)
        return
    if callback_data.action in {"filter", "page"}:
        await render_booking_page(
            callback.message, period=callback_data.period, staff_id=callback_data.staff_id,
            page=callback_data.page, business=business, session=session, t=t,
        )
        await callback.answer()
        return
    target_status = {"done": "done", "no_show": "no_show", "cancel": "cancelled"}.get(callback_data.action)
    if target_status is None:
        await callback.answer(t("admin_booking_status_invalid"), show_alert=True)
        return
    updated = await service.transition_booking_status(business.id, callback_data.booking_id, target_status)
    if updated is None:
        await callback.answer(t("admin_booking_status_invalid"), show_alert=True)
        return
    booking, customer, item, _member = updated
    await session.commit()
    if target_status == "cancelled":
        language = customer.language if customer.language in {"uz", "ru"} else "uz"
        local_t = translator(language)
        try:
            await bot.send_message(
                customer.tg_id,
                local_t("admin_cancelled_booking_notice", service=item.name),
            )
        except Exception:
            logger.exception(
                "Could not notify customer about admin cancellation",
                extra={"business_id": business.id, "booking_id": booking.id, "customer_id": customer.id},
            )
    await callback.message.answer(t("admin_booking_status_updated"))
    await render_booking_page(
        callback.message, period=callback_data.period, staff_id=callback_data.staff_id,
        page=callback_data.page, business=business, session=session, t=t,
    )
    await callback.answer()
