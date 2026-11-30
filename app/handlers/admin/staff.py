import logging

from aiogram import Bot, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models import Business
from app.keyboards.billing import upgrade_keyboard

from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.keyboards.admin import StaffCallback, StaffServiceCallback, schedule_days_keyboard, staff_detail_keyboard, staff_list_keyboard, staff_services_keyboard
from app.services.catalog import CatalogService, StaffLimitReachedError
from app.states.admin import StaffAdminFlow
from app.utils.i18n import Translator

router = Router(name="admin_staff")
logger = logging.getLogger(__name__)


async def _list(message: Message, session: AsyncSession, business_id: int, t: Translator) -> None:
    staff = await CatalogService(session).list_staff(business_id, include_inactive=True)
    await message.answer(t("admin_staff_title"), reply_markup=staff_list_keyboard(staff, t))


async def _services(message: Message, session: AsyncSession, business_id: int, staff_id: int, t: Translator) -> None:
    catalog = CatalogService(session)
    member = await catalog.staff_member(business_id, staff_id)
    if member is None:
        await message.answer(t("admin_item_missing")); return
    available = await catalog.list_services(business_id)
    selected = await catalog.staff_services(business_id, staff_id)
    await message.answer(t("admin_staff_services_title", name=member.name), reply_markup=staff_services_keyboard(staff_id, available, {s.id for s in selected}, t))


@router.message(LocalizedText("admin_staff"), IsBusinessAdmin())
async def open_staff(message: Message, session: AsyncSession, business_id: int, t: Translator) -> None:
    await _list(message, session, business_id, t)


@router.callback_query(StaffCallback.filter(), IsBusinessAdmin())
async def staff_action(callback: CallbackQuery, callback_data: StaffCallback, state: FSMContext, session: AsyncSession, business_id: int, t: Translator) -> None:
    catalog = CatalogService(session)
    action, staff_id = callback_data.action, callback_data.staff_id
    if action == "list":
        await _list(callback.message, session, business_id, t)
    elif action == "add":
        await state.set_state(StaffAdminFlow.name)
        await callback.message.answer(t("admin_staff_name_prompt"))
    else:
        member = await catalog.staff_member(business_id, staff_id)
        if member is None:
            await callback.answer(t("admin_item_missing"), show_alert=True); return
        if action == "view":
            await callback.message.answer(t("admin_staff_detail", name=member.name), reply_markup=staff_detail_keyboard(member, t))
        elif action == "deactivate":
            await catalog.deactivate_staff(business_id, staff_id)
            await callback.message.answer(t("admin_staff_deactivated"))
            await _list(callback.message, session, business_id, t)
        elif action == "services":
            await _services(callback.message, session, business_id, staff_id, t)
        elif action in {"schedule", "day_off"}:
            if action == "schedule":
                await state.update_data(schedule_staff_id=staff_id, schedule_days=[])
                await callback.message.answer(t("admin_schedule_choose_days"), reply_markup=schedule_days_keyboard(staff_id, set(), t))
            else:
                from app.states.admin import ScheduleAdminFlow
                await state.update_data(day_off_staff_id=staff_id)
                await state.set_state(ScheduleAdminFlow.day_off_date)
                await callback.message.answer(t("admin_day_off_date_prompt"))
        else:
            await callback.answer(t("admin_invalid_selection"), show_alert=True); return
    await callback.answer()


@router.message(StaffAdminFlow.name, IsBusinessAdmin())
async def add_staff_name(message: Message, state: FSMContext, session: AsyncSession, business_id: int, business: Business, bot: Bot, t: Translator) -> None:
    name = (message.text or "").strip()
    if not name or len(name) > 200:
        await message.answer(t("admin_staff_name_invalid")); return
    try:
        await CatalogService(session).add_staff(business_id, name)
    except StaffLimitReachedError:
        await message.answer(t("admin_staff_limit"), reply_markup=upgrade_keyboard(t))
        try:
            await bot.send_message(business.owner_tg_id, t("admin_staff_limit"), reply_markup=upgrade_keyboard(t))
        except Exception:
            logger.exception("Failed to notify owner about staff quota", extra={"business_id": business_id})
        return
    except Exception:
        logger.exception("Could not create staff", extra={"business_id": business_id})
        await message.answer(t("error")); return
    await state.clear()
    await message.answer(t("admin_staff_added"))
    await _list(message, session, business_id, t)


@router.callback_query(StaffServiceCallback.filter(), IsBusinessAdmin())
async def staff_service_action(callback: CallbackQuery, callback_data: StaffServiceCallback, session: AsyncSession, business_id: int, t: Translator) -> None:
    catalog = CatalogService(session)
    if callback_data.action == "toggle":
        try:
            await catalog.toggle_staff_service(business_id, callback_data.staff_id, callback_data.service_id)
        except ValueError:
            await callback.answer(t("admin_invalid_selection"), show_alert=True); return
        await _services(callback.message, session, business_id, callback_data.staff_id, t)
    elif callback_data.action == "done":
        member = await catalog.staff_member(business_id, callback_data.staff_id)
        if member is None:
            await callback.answer(t("admin_item_missing"), show_alert=True); return
        await callback.message.answer(t("admin_staff_detail", name=member.name), reply_markup=staff_detail_keyboard(member, t))
    await callback.answer()
