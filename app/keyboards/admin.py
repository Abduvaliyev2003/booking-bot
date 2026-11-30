from collections.abc import Iterable

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.db.models import Service, Staff
from app.utils.i18n import Translator


class AdminMenuCallback(CallbackData, prefix="adm"):
    action: str


class RegisterTimezoneCallback(CallbackData, prefix="rtz"):
    action: str


class RegisterConfirmCallback(CallbackData, prefix="reg"):
    action: str


class ServiceCallback(CallbackData, prefix="svc"):
    action: str
    service_id: int


class StaffCallback(CallbackData, prefix="stf"):
    action: str
    staff_id: int


class StaffServiceCallback(CallbackData, prefix="ssv"):
    action: str
    staff_id: int
    service_id: int


class ScheduleCallback(CallbackData, prefix="sch"):
    action: str
    staff_id: int
    weekday: int


def admin_menu_keyboard(t: Translator) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t("admin_services")), KeyboardButton(text=t("admin_staff"))],
            [KeyboardButton(text=t("admin_schedule")), KeyboardButton(text=t("admin_today"))],
            [KeyboardButton(text=t("admin_customer_link"))],
        ],
        resize_keyboard=True,
    )


def timezone_keyboard(t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=t("admin_timezone_default"), callback_data=RegisterTimezoneCallback(action="default").pack())
    builder.button(text=t("admin_timezone_other"), callback_data=RegisterTimezoneCallback(action="other").pack())
    builder.adjust(1)
    return builder.as_markup()


def registration_confirmation_keyboard(t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=t("admin_confirm"), callback_data=RegisterConfirmCallback(action="confirm").pack())
    builder.button(text=t("admin_cancel"), callback_data=RegisterConfirmCallback(action="cancel").pack())
    builder.adjust(2)
    return builder.as_markup()


def service_list_keyboard(services: Iterable[Service], t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for service in services:
        status = "✅" if service.is_active else "⏸"
        builder.button(
            text=f"{status} {service.name} · {service.price}",
            callback_data=ServiceCallback(action="view", service_id=service.id).pack(),
        )
    builder.button(text=t("admin_add_service"), callback_data=ServiceCallback(action="add", service_id=0).pack())
    builder.adjust(1)
    return builder.as_markup()


def service_detail_keyboard(service: Service, t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if service.is_active:
        builder.button(text=t("admin_edit_name"), callback_data=ServiceCallback(action="name", service_id=service.id).pack())
        builder.button(text=t("admin_edit_price"), callback_data=ServiceCallback(action="price", service_id=service.id).pack())
        builder.button(text=t("admin_edit_duration"), callback_data=ServiceCallback(action="duration", service_id=service.id).pack())
        builder.button(text=t("admin_deactivate"), callback_data=ServiceCallback(action="deactivate", service_id=service.id).pack())
    builder.button(text=t("admin_back"), callback_data=ServiceCallback(action="list", service_id=0).pack())
    builder.adjust(1)
    return builder.as_markup()


def staff_list_keyboard(staff: Iterable[Staff], t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for member in staff:
        marker = "✅" if member.is_active else "⏸"
        builder.button(text=f"{marker} {member.name}", callback_data=StaffCallback(action="view", staff_id=member.id).pack())
    builder.button(text=t("admin_add_staff"), callback_data=StaffCallback(action="add", staff_id=0).pack())
    builder.adjust(1)
    return builder.as_markup()


def staff_detail_keyboard(staff: Staff, t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if staff.is_active:
        builder.button(text=t("admin_staff_services"), callback_data=StaffCallback(action="services", staff_id=staff.id).pack())
        builder.button(text=t("admin_staff_schedule"), callback_data=StaffCallback(action="schedule", staff_id=staff.id).pack())
        builder.button(text=t("admin_day_off"), callback_data=StaffCallback(action="day_off", staff_id=staff.id).pack())
        builder.button(text=t("admin_deactivate"), callback_data=StaffCallback(action="deactivate", staff_id=staff.id).pack())
    builder.button(text=t("admin_back"), callback_data=StaffCallback(action="list", staff_id=0).pack())
    builder.adjust(1)
    return builder.as_markup()


def staff_services_keyboard(
    staff_id: int, services: Iterable[Service], selected_ids: set[int], t: Translator,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for service in services:
        marker = "☑" if service.id in selected_ids else "☐"
        builder.button(
            text=f"{marker} {service.name}",
            callback_data=StaffServiceCallback(action="toggle", staff_id=staff_id, service_id=service.id).pack(),
        )
    builder.button(text=t("admin_done"), callback_data=StaffServiceCallback(action="done", staff_id=staff_id, service_id=0).pack())
    builder.adjust(1)
    return builder.as_markup()


def schedule_staff_keyboard(staff: Iterable[Staff], t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for member in staff:
        builder.button(text=member.name, callback_data=ScheduleCallback(action="view", staff_id=member.id, weekday=-1).pack())
    builder.adjust(1)
    return builder.as_markup()


def schedule_days_keyboard(staff_id: int, selected: set[int], t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for weekday in range(7):
        marker = "✅" if weekday in selected else "▫️"
        builder.button(
            text=f"{marker} {t(f'weekday_{weekday}')}",
            callback_data=ScheduleCallback(action="toggle", staff_id=staff_id, weekday=weekday).pack(),
        )
    builder.adjust(4, 3)
    builder.button(text=t("admin_apply_all_days"), callback_data=ScheduleCallback(action="all", staff_id=staff_id, weekday=-1).pack())
    builder.button(text=t("admin_continue"), callback_data=ScheduleCallback(action="continue", staff_id=staff_id, weekday=-1).pack())
    builder.button(text=t("admin_add_day_off"), callback_data=ScheduleCallback(action="day_off", staff_id=staff_id, weekday=-1).pack())
    builder.adjust(4, 3, 1, 2)
    return builder.as_markup()
