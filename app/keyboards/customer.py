from collections.abc import Iterable
from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.filters.callback_data import CallbackData

from app.db.models import Booking, Service, Staff
from app.utils.i18n import Translator


class ReviewCallback(CallbackData, prefix="rev"):
    action: str
    business_id: int
    booking_id: int
    rating: int


def review_rating_keyboard(business_id: int, booking_id: int, t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for rating in range(1, 6):
        builder.button(text="⭐" * rating, callback_data=ReviewCallback(action="rate", business_id=business_id, booking_id=booking_id, rating=rating).pack())
    builder.adjust(5)
    return builder.as_markup()


def review_comment_keyboard(business_id: int, booking_id: int, rating: int, t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=t("review_skip_comment"), callback_data=ReviewCallback(action="skip", business_id=business_id, booking_id=booking_id, rating=rating).pack())
    return builder.as_markup()


class BookingCallback(CallbackData, prefix="book"):
    action: str
    item_id: int


class BookingDateCallback(CallbackData, prefix="bday"):
    day: str


class BookingSlotCallback(CallbackData, prefix="bslot"):
    start_ts: int
    staff_id: int


class MyBookingCallback(CallbackData, prefix="mybook"):
    action: str
    business_id: int
    booking_id: int


def service_picker(services: Iterable[Service], t: Translator, *, back: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for service in services:
        builder.button(text=f"{service.name} · {service.price}", callback_data=BookingCallback(action="service", item_id=service.id).pack())
    if back:
        builder.button(text=t("booking_back"), callback_data=BookingCallback(action="back_menu", item_id=0).pack())
    builder.adjust(1)
    return builder.as_markup()


def staff_picker(staff: Iterable[Staff], t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for member in staff:
        builder.button(text=member.name, callback_data=BookingCallback(action="staff", item_id=member.id).pack())
    builder.button(text=t("booking_any_staff"), callback_data=BookingCallback(action="staff", item_id=0).pack())
    builder.button(text=t("booking_back"), callback_data=BookingCallback(action="back_services", item_id=0).pack())
    builder.adjust(1)
    return builder.as_markup()


def dates_picker(days: Iterable[date], t: Translator, *, back_action: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for day in days:
        builder.button(text=day.strftime("%d.%m"), callback_data=BookingDateCallback(day=day.isoformat()).pack())
    builder.button(text=t("booking_back"), callback_data=BookingCallback(action=back_action, item_id=0).pack())
    builder.adjust(4)
    return builder.as_markup()


def slots_picker(slots: Iterable[tuple[datetime, Staff]], timezone_name: str, t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    zone = ZoneInfo(timezone_name)
    for instant, member in slots:
        label = instant.astimezone(zone).strftime("%H:%M")
        builder.button(
            text=label,
            callback_data=BookingSlotCallback(start_ts=int(instant.timestamp()), staff_id=member.id).pack(),
        )
    builder.button(text=t("booking_back"), callback_data=BookingCallback(action="back_dates", item_id=0).pack())
    builder.adjust(4)
    return builder.as_markup()


def confirmation_keyboard(t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=t("booking_confirm"), callback_data=BookingCallback(action="confirm", item_id=0).pack())
    builder.button(text=t("booking_cancel"), callback_data=BookingCallback(action="cancel_flow", item_id=0).pack())
    builder.button(text=t("booking_back"), callback_data=BookingCallback(action="back_slots", item_id=0).pack())
    builder.adjust(2, 1)
    return builder.as_markup()


def booking_cancel_confirmation(business_id: int, booking_id: int, t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=t("booking_confirm"), callback_data=MyBookingCallback(action="cancel", business_id=business_id, booking_id=booking_id).pack())
    builder.button(text=t("booking_keep"), callback_data=MyBookingCallback(action="keep", business_id=business_id, booking_id=booking_id).pack())
    builder.adjust(2)
    return builder.as_markup()


def my_bookings_keyboard(bookings: Iterable[tuple[Booking, Service, Staff]], business_id: int, timezone_name: str, t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    zone = ZoneInfo(timezone_name)
    for booking, service, staff in bookings:
        local = booking.start_at.astimezone(zone)
        label = f"{local:%d.%m %H:%M} · {service.name} · {staff.name}"
        builder.button(text=label, callback_data=MyBookingCallback(action="prompt", business_id=business_id, booking_id=booking.id).pack())
    builder.adjust(1)
    return builder.as_markup()


def reminder_cancel_keyboard(business_id: int, booking_id: int, cancel_label: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=cancel_label,
        callback_data=MyBookingCallback(action="prompt", business_id=business_id, booking_id=booking_id).pack(),
    )
    return builder.as_markup()
