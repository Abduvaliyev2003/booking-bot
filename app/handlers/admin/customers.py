from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.keyboards.admin import AdminCustomerCallback, admin_customer_list_keyboard
from app.services.booking import BookingService
from app.states.admin import AdminCustomerFlow
from app.utils.i18n import Translator

router = Router(name="admin_customers")
PAGE_SIZE = 10


async def _render_list(
    message: Message, *, business_id: int, query: str | None, page: int,
    session: AsyncSession, t: Translator,
) -> None:
    customers, total = await BookingService(session).search_customers(
        business_id, query, offset=page * PAGE_SIZE, limit=PAGE_SIZE,
    )
    if total == 0:
        await message.answer(t("admin_customers_empty"), reply_markup=admin_customer_list_keyboard([], page=0, total=0, t=t))
        return
    await message.answer(
        t("admin_customers_title", page=page + 1, pages=max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)),
        reply_markup=admin_customer_list_keyboard(customers, page=page, total=total, t=t),
    )


@router.message(Command("customers"), IsBusinessAdmin())
@router.message(LocalizedText("admin_customers"), IsBusinessAdmin())
async def open_customers(message: Message, state: FSMContext, session: AsyncSession, business: Business, t: Translator) -> None:
    await state.update_data(admin_customer_query=None)
    await state.set_state(None)
    await _render_list(message, business_id=business.id, query=None, page=0, session=session, t=t)


@router.callback_query(AdminCustomerCallback.filter(F.action == "search"), IsBusinessAdmin())
async def begin_search(callback: CallbackQuery, state: FSMContext, t: Translator) -> None:
    await state.set_state(AdminCustomerFlow.search)
    await callback.message.answer(t("admin_customer_search_prompt"))
    await callback.answer()


@router.message(AdminCustomerFlow.search, IsBusinessAdmin())
async def apply_search(message: Message, state: FSMContext, session: AsyncSession, business: Business, t: Translator) -> None:
    query = (message.text or "").strip()
    if not query or len(query) > 200:
        await message.answer(t("admin_customer_search_invalid"))
        return
    await state.update_data(admin_customer_query=query)
    await state.set_state(None)
    await _render_list(message, business_id=business.id, query=query, page=0, session=session, t=t)


@router.callback_query(AdminCustomerCallback.filter(F.action == "page"), IsBusinessAdmin())
async def customer_page(callback: CallbackQuery, callback_data: AdminCustomerCallback, state: FSMContext, session: AsyncSession, business: Business, t: Translator) -> None:
    data = await state.get_data()
    await _render_list(
        callback.message, business_id=business.id, query=data.get("admin_customer_query"),
        page=callback_data.page, session=session, t=t,
    )
    await callback.answer()


@router.callback_query(AdminCustomerCallback.filter(F.action == "view"), IsBusinessAdmin())
async def customer_detail(callback: CallbackQuery, callback_data: AdminCustomerCallback, session: AsyncSession, business: Business, t: Translator) -> None:
    result = await BookingService(session).customer_profile(business.id, callback_data.customer_id)
    if result is None:
        await callback.answer(t("admin_item_missing"), show_alert=True)
        return
    customer, history, visits, no_shows = result
    zone = ZoneInfo(business.timezone)
    if history:
        history_text = "\n".join(
            f"{booking.start_at.astimezone(zone):%d.%m.%Y %H:%M} · {service.name} · {t(f'booking_status_{booking.status}') }"
            for booking, service, _staff in history
        )
    else:
        history_text = t("admin_customer_history_empty")
    builder = InlineKeyboardBuilder()
    builder.button(text=t("admin_back"), callback_data=AdminCustomerCallback(action="page", customer_id=0, page=callback_data.page).pack())
    await callback.message.answer(
        t("admin_customer_profile", name=customer.name, phone=customer.phone, visits=visits,
          no_shows=no_shows, history=history_text),
        reply_markup=builder.as_markup(),
    )
    await callback.answer()


