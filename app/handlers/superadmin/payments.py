import logging
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.filters.superadmin import IsSuperAdmin
from app.repositories.payment import PaymentRepository
from app.services.billing import BillingError, BillingService
from app.states.superadmin import ManualGrantFlow
from app.utils.i18n import Translator

router = Router(name="superadmin_payments")
logger = logging.getLogger(__name__)


class SuperPaymentCallback(CallbackData, prefix="sapay"):
    action: str
    business_id: int
    payment_id: int
    status: str = ""


class GrantPlanCallback(CallbackData, prefix="sagr"):
    plan_id: int


def _som(amount_tiyin: int) -> str:
    return f"{amount_tiyin // 100:,}".replace(",", " ")


def _amount(amount: int, currency: str) -> str:
    return f"{amount} ⭐" if currency == "XTR" else f"{_som(amount)} so‘m"


def _status_keyboard(business_id: int, payment_id: int, t: Translator):
    builder = InlineKeyboardBuilder()
    for status in ("pending", "paid", "failed", "refunded"):
        builder.button(text=t(f"payment_status_{status}"), callback_data=SuperPaymentCallback(action="status", business_id=business_id, payment_id=payment_id, status=status).pack())
    builder.adjust(2)
    return builder.as_markup()


@router.message(Command("sa_payments"), IsSuperAdmin())
async def payments(message: Message, session: AsyncSession, t: Translator) -> None:
    rows, revenue, plans = await BillingService(session).superadmin_overview()
    count_text = "\n".join(t("sa_plan_business_count", plan=name, count=count) for name, count in plans)
    builder = InlineKeyboardBuilder()
    revenue_text = ", ".join(t("sa_revenue_item", currency=currency, amount=_amount(amount, currency)) for currency, amount in revenue) or "0"
    lines = [t("sa_payment_summary", revenue=revenue_text), count_text]
    for payment, business, plan in rows:
        lines.append(t("sa_payment_row", payment_id=payment.id, business=business.name, business_id=business.id, plan=plan.name, amount=_amount(payment.amount, payment.currency), status=t(f"payment_status_{payment.status}"), provider=payment.provider))
        builder.button(text=t("sa_payment_change_status", payment_id=payment.id), callback_data=SuperPaymentCallback(action="choose", business_id=business.id, payment_id=payment.id).pack())
    builder.adjust(1)
    await message.answer("\n\n".join(line for line in lines if line), reply_markup=builder.as_markup() if rows else None)


@router.callback_query(SuperPaymentCallback.filter(), IsSuperAdmin())
async def payment_action(callback: CallbackQuery, callback_data: SuperPaymentCallback, session: AsyncSession, t: Translator) -> None:
    if callback_data.action == "choose":
        await callback.message.answer(t("sa_payment_choose_status"), reply_markup=_status_keyboard(callback_data.business_id, callback_data.payment_id, t))
        await callback.answer()
        return
    if callback_data.action != "status":
        await callback.answer(t("sa_payment_missing"), show_alert=True)
        return
    try:
        payment = await BillingService(session).set_payment_status(callback_data.business_id, callback_data.payment_id, callback_data.status)
        await session.commit()
    except BillingError:
        await callback.answer(t("sa_payment_missing"), show_alert=True)
        return
    logger.warning("Superadmin payment status override", extra={"business_id": payment.business_id, "payment_id": payment.id, "status": payment.status})
    await callback.answer(t("sa_payment_status_saved"))


@router.message(Command("sa_grant"), IsSuperAdmin())
async def begin_grant(message: Message, state: FSMContext, t: Translator) -> None:
    await state.clear()
    await state.set_state(ManualGrantFlow.business_id)
    await message.answer(t("sa_grant_business_prompt"))


@router.message(ManualGrantFlow.business_id, IsSuperAdmin())
async def grant_business(message: Message, state: FSMContext, session: AsyncSession, t: Translator) -> None:
    try:
        business_id = int((message.text or "").strip())
    except ValueError:
        await message.answer(t("sa_grant_business_invalid"))
        return
    repo = PaymentRepository(session)
    if await repo.business(business_id) is None:
        await message.answer(t("sa_grant_business_invalid"))
        return
    await state.update_data(grant_business_id=business_id)
    from app.repositories.plan import PlanRepository
    plans = await PlanRepository(session).list_active()
    builder = InlineKeyboardBuilder()
    for plan in plans:
        builder.button(text=plan.name, callback_data=GrantPlanCallback(plan_id=plan.id).pack())
    builder.adjust(1)
    await message.answer(t("sa_grant_plan_prompt"), reply_markup=builder.as_markup())


@router.callback_query(GrantPlanCallback.filter(), IsSuperAdmin())
async def grant_plan(callback: CallbackQuery, callback_data: GrantPlanCallback, state: FSMContext, session: AsyncSession, t: Translator) -> None:
    plan = await BillingService(session).plans.get(callback_data.plan_id)
    data = await state.get_data()
    if plan is None or not data.get("grant_business_id"):
        await callback.answer(t("sa_grant_business_invalid"), show_alert=True)
        return
    await state.update_data(grant_plan_id=plan.id)
    await state.set_state(ManualGrantFlow.months)
    await callback.message.answer(t("sa_grant_months_prompt"))
    await callback.answer()


@router.message(ManualGrantFlow.months, IsSuperAdmin())
async def grant_months(message: Message, state: FSMContext, t: Translator) -> None:
    try:
        months = int((message.text or "").strip())
        if not 1 <= months <= 24:
            raise ValueError
    except ValueError:
        await message.answer(t("sa_grant_months_invalid"))
        return
    await state.update_data(grant_months=months)
    await state.set_state(ManualGrantFlow.amount_som)
    await message.answer(t("sa_grant_amount_prompt"))


@router.message(ManualGrantFlow.amount_som, IsSuperAdmin())
async def grant_amount(message: Message, state: FSMContext, session: AsyncSession, t: Translator) -> None:
    try:
        amount_som = int((message.text or "").strip())
        if amount_som < 0:
            raise ValueError
    except ValueError:
        await message.answer(t("sa_grant_amount_invalid"))
        return
    data = await state.get_data()
    try:
        subscription, payment = await BillingService(session).manual_grant(
            business_id=int(data["grant_business_id"]), plan_id=int(data["grant_plan_id"]),
            months=int(data["grant_months"]), amount_tiyin=amount_som * 100,
        )
        await session.commit()
    except BillingError:
        await state.clear()
        await message.answer(t("sa_grant_business_invalid"))
        return
    await state.clear()
    logger.info("Superadmin granted subscription", extra={"business_id": payment.business_id, "payment_id": payment.id, "subscription_id": subscription.id, "amount_minor": payment.amount})
    await message.answer(t("sa_grant_done", payment_id=payment.id, ends_at=subscription.ends_at.strftime("%d.%m.%Y"), amount=_som(payment.amount)))
