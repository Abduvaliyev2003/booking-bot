import logging
import re
from datetime import date, time

from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.keyboards.admin import ScheduleCallback, schedule_days_keyboard, schedule_staff_keyboard
from app.services.catalog import CatalogService
from app.states.admin import ScheduleAdminFlow
from app.utils.i18n import Translator

router = Router(name="admin_schedule")
logger = logging.getLogger(__name__)


async def _staff_picker(message: Message, session: AsyncSession, business_id: int, t: Translator) -> None:
    members = await CatalogService(session).list_staff(business_id)
    await message.answer(t("admin_schedule_staff_title"), reply_markup=schedule_staff_keyboard(members, t))


async def _show_schedule(message: Message, session: AsyncSession, business_id: int, staff_id: int, t: Translator) -> None:
    catalog = CatalogService(session)
    member = await catalog.staff_member(business_id, staff_id)
    if member is None:
        await message.answer(t("admin_item_missing")); return
    rows = await catalog.schedule(business_id, staff_id)
    days = await catalog.days_off(business_id, staff_id)
    schedule_text = "\n".join(f"{t(f'weekday_{row.weekday}')}: {row.start_time:%H:%M}–{row.end_time:%H:%M}" for row in rows) or t("admin_schedule_empty")
    off_text = "\n".join(f"{item.day.isoformat()} · {item.reason or '—'}" for item in days) or t("admin_day_off_empty")
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text=t("admin_schedule_edit"), callback_data=ScheduleCallback(action="edit", staff_id=staff_id, weekday=-1).pack())
    builder.button(text=t("admin_add_day_off"), callback_data=ScheduleCallback(action="day_off", staff_id=staff_id, weekday=-1).pack())
    builder.button(text=t("admin_back"), callback_data=ScheduleCallback(action="staff", staff_id=0, weekday=-1).pack())
    builder.adjust(1)
    await message.answer(t("admin_schedule_view", name=member.name, schedule=schedule_text, days_off=off_text), reply_markup=builder.as_markup())


@router.message(LocalizedText("admin_schedule"), IsBusinessAdmin())
async def open_schedule(message: Message, session: AsyncSession, business_id: int, t: Translator) -> None:
    await _staff_picker(message, session, business_id, t)


@router.callback_query(ScheduleCallback.filter(), IsBusinessAdmin())
async def schedule_action(callback: CallbackQuery, callback_data: ScheduleCallback, state: FSMContext, session: AsyncSession, business_id: int, t: Translator) -> None:
    catalog = CatalogService(session)
    action, staff_id, weekday = callback_data.action, callback_data.staff_id, callback_data.weekday
    if action == "staff":
        await _staff_picker(callback.message, session, business_id, t)
    elif action == "view":
        if await catalog.staff_member(business_id, staff_id) is None:
            await callback.answer(t("admin_item_missing"), show_alert=True); return
        await _show_schedule(callback.message, session, business_id, staff_id, t)
    elif action == "edit":
        if await catalog.staff_member(business_id, staff_id) is None:
            await callback.answer(t("admin_item_missing"), show_alert=True); return
        await state.update_data(schedule_staff_id=staff_id, schedule_days=[])
        await callback.message.answer(t("admin_schedule_choose_days"), reply_markup=schedule_days_keyboard(staff_id, set(), t))
    elif action == "toggle":
        if await catalog.staff_member(business_id, staff_id) is None:
            await callback.answer(t("admin_item_missing"), show_alert=True); return
        data = await state.get_data()
        days = set(data.get("schedule_days", []))
        days.symmetric_difference_update({weekday})
        await state.update_data(schedule_staff_id=staff_id, schedule_days=sorted(days))
        await callback.message.edit_reply_markup(reply_markup=schedule_days_keyboard(staff_id, days, t))
    elif action in {"all", "continue"}:
        data = await state.get_data()
        days = list(range(7)) if action == "all" else data.get("schedule_days", [])
        if not days:
            await callback.answer(t("admin_schedule_select_at_least_one"), show_alert=True); return
        await state.update_data(schedule_staff_id=staff_id, schedule_days=days)
        await state.set_state(ScheduleAdminFlow.start_time)
        await callback.message.answer(t("admin_schedule_start_prompt"))
    elif action == "day_off":
        if await catalog.staff_member(business_id, staff_id) is None:
            await callback.answer(t("admin_item_missing"), show_alert=True); return
        await state.update_data(day_off_staff_id=staff_id)
        await state.set_state(ScheduleAdminFlow.day_off_date)
        await callback.message.answer(t("admin_day_off_date_prompt"))
    else:
        await callback.answer(t("admin_invalid_selection"), show_alert=True); return
    await callback.answer()


@router.message(ScheduleAdminFlow.start_time, IsBusinessAdmin())
async def schedule_start(message: Message, state: FSMContext, t: Translator) -> None:
    value = (message.text or "").strip()
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        await message.answer(t("admin_schedule_time_invalid")); return
    await state.update_data(schedule_start=value)
    await state.set_state(ScheduleAdminFlow.end_time)
    await message.answer(t("admin_schedule_end_prompt"))


@router.message(ScheduleAdminFlow.end_time, IsBusinessAdmin())
async def schedule_end(message: Message, state: FSMContext, session: AsyncSession, business_id: int, t: Translator) -> None:
    value = (message.text or "").strip()
    data = await state.get_data()
    try:
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value): raise ValueError
        start, end = time.fromisoformat(data["schedule_start"]), time.fromisoformat(value)
        if end <= start: raise ValueError
        await CatalogService(session).set_schedule(business_id, data["schedule_staff_id"], data["schedule_days"], start, end)
    except ValueError:
        await message.answer(t("admin_schedule_time_invalid")); return
    except Exception:
        logger.exception("Could not save working hours", extra={"business_id": business_id})
        await message.answer(t("error")); return
    staff_id = data["schedule_staff_id"]
    await state.clear()
    await message.answer(t("admin_schedule_saved"))
    await _show_schedule(message, session, business_id, staff_id, t)


@router.message(ScheduleAdminFlow.day_off_date, IsBusinessAdmin())
async def day_off_date(message: Message, state: FSMContext, t: Translator) -> None:
    try:
        day = date.fromisoformat((message.text or "").strip())
        if day < date.today(): raise ValueError
    except ValueError:
        await message.answer(t("admin_day_off_date_invalid")); return
    await state.update_data(day_off_date=day.isoformat())
    await state.set_state(ScheduleAdminFlow.day_off_reason)
    await message.answer(t("admin_day_off_reason_prompt"))


@router.message(ScheduleAdminFlow.day_off_reason, IsBusinessAdmin())
async def day_off_reason(message: Message, state: FSMContext, session: AsyncSession, business_id: int, t: Translator) -> None:
    reason = (message.text or "").strip()
    if not reason or len(reason) > 255:
        await message.answer(t("admin_day_off_reason_invalid")); return
    data = await state.get_data()
    try:
        added = await CatalogService(session).add_day_off(business_id, data["day_off_staff_id"], date.fromisoformat(data["day_off_date"]), reason)
    except Exception:
        logger.exception("Could not save day off", extra={"business_id": business_id})
        await message.answer(t("error")); return
    staff_id = data["day_off_staff_id"]
    await state.clear()
    await message.answer(t("admin_day_off_saved" if added else "admin_day_off_duplicate"))
    await _show_schedule(message, session, business_id, staff_id, t)
