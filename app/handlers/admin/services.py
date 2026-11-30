import logging
from decimal import Decimal, InvalidOperation

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.keyboards.admin import ServiceCallback, service_detail_keyboard, service_list_keyboard
from app.services.catalog import CatalogService
from app.states.admin import ServiceAdminFlow
from app.utils.i18n import Translator

router = Router(name="admin_services")
logger = logging.getLogger(__name__)


async def _show_list(message: Message, session: AsyncSession, business_id: int, t: Translator) -> None:
    services = await CatalogService(session).list_services(business_id, include_inactive=True)
    await message.answer(t("admin_services_title"), reply_markup=service_list_keyboard(services, t))


@router.message(LocalizedText("admin_services"), IsBusinessAdmin())
async def open_services(message: Message, session: AsyncSession, business_id: int, t: Translator) -> None:
    await _show_list(message, session, business_id, t)


@router.callback_query(ServiceCallback.filter(), IsBusinessAdmin())
async def service_action(callback: CallbackQuery, callback_data: ServiceCallback, state: FSMContext, session: AsyncSession, business_id: int, t: Translator) -> None:
    catalog = CatalogService(session)
    action, service_id = callback_data.action, callback_data.service_id
    if action == "list":
        await _show_list(callback.message, session, business_id, t)
    elif action == "add":
        await state.set_state(ServiceAdminFlow.add_name)
        await callback.message.answer(t("admin_service_name_prompt"))
    else:
        service = await catalog.service(business_id, service_id)
        if service is None:
            await callback.answer(t("admin_item_missing"), show_alert=True)
            return
        if action == "view":
            await callback.message.answer(t("admin_service_detail", name=service.name, price=service.price, duration=service.duration_min), reply_markup=service_detail_keyboard(service, t))
        elif action == "deactivate":
            await catalog.deactivate_service(business_id, service_id)
            await callback.message.answer(t("admin_service_deactivated"))
            await _show_list(callback.message, session, business_id, t)
        elif action in {"name", "price", "duration"}:
            await state.update_data(service_id=service_id)
            field = {"name": (ServiceAdminFlow.edit_name, "admin_service_name_prompt"), "price": (ServiceAdminFlow.edit_price, "admin_service_price_prompt"), "duration": (ServiceAdminFlow.edit_duration, "admin_service_duration_prompt")}[action]
            await state.set_state(field[0])
            await callback.message.answer(t(field[1]))
        else:
            await callback.answer(t("admin_invalid_selection"), show_alert=True)
            return
    await callback.answer()


@router.message(ServiceAdminFlow.add_name, IsBusinessAdmin())
async def add_name(message: Message, state: FSMContext, t: Translator) -> None:
    name = (message.text or "").strip()
    if not name or len(name) > 200:
        await message.answer(t("admin_service_name_invalid"))
        return
    await state.update_data(service_name=name)
    await state.set_state(ServiceAdminFlow.add_price)
    await message.answer(t("admin_service_price_prompt"))


@router.message(ServiceAdminFlow.add_price, IsBusinessAdmin())
async def add_price(message: Message, state: FSMContext, t: Translator) -> None:
    try:
        price = Decimal((message.text or "").strip())
        if not price.is_finite() or price <= 0:
            raise InvalidOperation
    except InvalidOperation:
        await message.answer(t("admin_service_price_invalid"))
        return
    await state.update_data(service_price=str(price))
    await state.set_state(ServiceAdminFlow.add_duration)
    await message.answer(t("admin_service_duration_prompt"))


@router.message(ServiceAdminFlow.add_duration, IsBusinessAdmin())
async def add_duration(message: Message, state: FSMContext, session: AsyncSession, business_id: int, t: Translator) -> None:
    try:
        duration = int((message.text or "").strip())
        if duration <= 0 or duration % 5:
            raise ValueError
    except ValueError:
        await message.answer(t("admin_service_duration_invalid"))
        return
    data = await state.get_data()
    try:
        await CatalogService(session).add_service(business_id, data["service_name"], Decimal(data["service_price"]), duration)
    except Exception:
        logger.exception("Could not create service", extra={"business_id": business_id})
        await message.answer(t("error"))
        return
    await state.clear()
    await message.answer(t("admin_service_added"))
    await _show_list(message, session, business_id, t)


async def _edit(message: Message, state: FSMContext, session: AsyncSession, business_id: int, value: str, field: str, t: Translator) -> None:
    data = await state.get_data()
    service_id = data.get("service_id")
    try:
        if field == "name":
            if not value or len(value) > 200: raise ValueError
            await CatalogService(session).update_service(business_id, service_id, name=value)
        elif field == "price":
            price = Decimal(value)
            if not price.is_finite() or price <= 0: raise ValueError
            await CatalogService(session).update_service(business_id, service_id, price=price)
        else:
            duration = int(value)
            if duration <= 0 or duration % 5: raise ValueError
            await CatalogService(session).update_service(business_id, service_id, duration_min=duration)
    except (ValueError, InvalidOperation):
        await message.answer(t(f"admin_service_{field}_invalid"))
        return
    except Exception:
        logger.exception("Could not update service", extra={"business_id": business_id, "service_id": service_id})
        await message.answer(t("error"))
        return
    await state.clear()
    await message.answer(t("admin_service_updated"))
    await _show_list(message, session, business_id, t)


@router.message(ServiceAdminFlow.edit_name, IsBusinessAdmin())
async def edit_name(message: Message, state: FSMContext, session: AsyncSession, business_id: int, t: Translator) -> None:
    await _edit(message, state, session, business_id, (message.text or "").strip(), "name", t)


@router.message(ServiceAdminFlow.edit_price, IsBusinessAdmin())
async def edit_price(message: Message, state: FSMContext, session: AsyncSession, business_id: int, t: Translator) -> None:
    await _edit(message, state, session, business_id, (message.text or "").strip(), "price", t)


@router.message(ServiceAdminFlow.edit_duration, IsBusinessAdmin())
async def edit_duration(message: Message, state: FSMContext, session: AsyncSession, business_id: int, t: Translator) -> None:
    await _edit(message, state, session, business_id, (message.text or "").strip(), "duration", t)
