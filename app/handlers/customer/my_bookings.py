import logging
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.keyboards.customer import MyBookingCallback, booking_cancel_confirmation, my_bookings_keyboard
from app.services.booking import BookingService
from app.services.booking import CANCELLATION_CUTOFF
from app.utils.i18n import Translator, translator
from app.services.start import StartService

router = Router(name="customer_my_bookings")
logger = logging.getLogger(__name__)


@router.message(Command("mybookings"))
@router.message(Command("my_bookings"))
@router.message(F.text, lambda message, t: message.text == t("menu_bookings"))
async def list_bookings(message: Message, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if business is None:
        businesses = await StartService(session).businesses_for_customer(message.from_user.id)
        if not businesses:
            await message.answer(t("start_link_hint")); return
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=row[0].name, callback_data=f"mybiz:{row[0].slug}")] for row in businesses
        ])
        await message.answer(t("choose_business_for_bookings"), reply_markup=markup)
        return
    await render_bookings(message, session, business, t, message.from_user.id)


async def render_bookings(message: Message, session: AsyncSession, business: Business, t: Translator, tg_id: int) -> None:
    service = BookingService(session)
    customer = await service.get_customer(business.id, tg_id)
    details = await service.customer_booking_details(business.id, customer.id) if customer else []
    if not details:
        await message.answer(t("no_bookings")); return
    zone = ZoneInfo(business.timezone)
    formatted = "\n".join(
        f"{booking.start_at.astimezone(zone):%d.%m.%Y %H:%M} · {item.name} · {staff.name}"
        for booking, item, staff in details
    )
    await message.answer(t("my_bookings_list", bookings=formatted), reply_markup=my_bookings_keyboard(details, business.id, business.timezone, t))


@router.callback_query(F.data.startswith("mybiz:"))
async def choose_business_for_bookings(callback: CallbackQuery, session: AsyncSession, t: Translator) -> None:
    slug = callback.data.split(":", 1)[1]
    business = await StartService(session).business_by_slug(slug)
    if business is None:
        await callback.answer(t("business_missing"), show_alert=True)
    else:
        await render_bookings(callback.message, session, business, t, callback.from_user.id)
        await callback.answer()


@router.callback_query(MyBookingCallback.filter(F.action == "prompt"))
async def ask_cancel(callback: CallbackQuery, callback_data: MyBookingCallback, session: AsyncSession) -> None:
    service = BookingService(session)
    selected_business = await service.business_by_id(callback_data.business_id)
    customer = await service.get_customer(callback_data.business_id, callback.from_user.id)
    local_t = translator(customer.language if customer and customer.language in {"uz", "ru"} else "uz")
    if selected_business is None:
        await callback.answer(local_t("business_missing"), show_alert=True); return
    detail = await service.customer_booking_detail(callback_data.business_id, customer.id, callback_data.booking_id) if customer else None
    if detail is None:
        await callback.answer(local_t("booking_stale"), show_alert=True); return
    booking, item, staff = detail
    local = booking.start_at.astimezone(ZoneInfo(selected_business.timezone))
    await callback.message.answer(
        local_t("booking_cancel_confirm", when=local.strftime("%d.%m.%Y %H:%M"), service=item.name, staff=staff.name),
        reply_markup=booking_cancel_confirmation(selected_business.id, booking.id, local_t),
    )
    await callback.answer()


@router.callback_query(MyBookingCallback.filter(F.action == "keep"))
async def keep_booking(callback: CallbackQuery, callback_data: MyBookingCallback, session: AsyncSession) -> None:
    service = BookingService(session)
    business = await service.business_by_id(callback_data.business_id)
    customer = await service.get_customer(callback_data.business_id, callback.from_user.id)
    local_t = translator(customer.language if customer and customer.language in {"uz", "ru"} else "uz")
    detail = await service.customer_booking_detail(callback_data.business_id, customer.id, callback_data.booking_id) if business and customer else None
    if detail is None:
        await callback.answer(local_t("booking_stale"), show_alert=True); return
    await callback.message.answer(local_t("booking_kept"))
    await callback.answer()


@router.callback_query(MyBookingCallback.filter(F.action == "cancel"))
async def cancel_booking(callback: CallbackQuery, callback_data: MyBookingCallback, session: AsyncSession, bot: Bot) -> None:
    service = BookingService(session)
    business = await service.business_by_id(callback_data.business_id)
    customer = await service.get_customer(callback_data.business_id, callback.from_user.id)
    local_t = translator(customer.language if customer and customer.language in {"uz", "ru"} else "uz")
    if business is None:
        await callback.answer(local_t("business_missing"), show_alert=True); return
    if customer is None:
        await callback.answer(local_t("booking_stale"), show_alert=True); return
    detail = await service.customer_booking_detail(callback_data.business_id, customer.id, callback_data.booking_id)
    if detail is None:
        await callback.answer(local_t("booking_stale"), show_alert=True); return
    booking, item, staff = detail
    if not await service.cancel_booking(business.id, customer.id, booking.id):
        hours = max(1, int((CANCELLATION_CUTOFF.total_seconds() + 3599) // 3600))
        await callback.message.answer(local_t("cancel_too_late", hours=hours))
        await callback.answer()
        return
    await session.commit()
    local = booking.start_at.astimezone(ZoneInfo(business.timezone))
    await callback.message.answer(local_t("booking_cancelled_detail", when=local.strftime("%d.%m.%Y %H:%M"), service=item.name))
    recipients = set(await service.booking_notice_recipients(business.id)) | {business.owner_tg_id}
    notice = local_t("owner_booking_cancelled", customer=customer.name, phone=customer.phone, service=item.name, when=local.strftime("%d.%m.%Y %H:%M"))
    for recipient in recipients:
        try:
            await bot.send_message(recipient, notice)
        except Exception:
            logger.exception("Failed to notify booking cancellation", extra={"business_id": business.id, "booking_id": booking.id, "recipient_id": recipient})
    await callback.answer()


@router.callback_query(F.data.startswith("mybook:"))
async def stale_my_booking_callback(callback: CallbackQuery, t: Translator) -> None:
    await callback.answer(t("booking_stale"), show_alert=True)
