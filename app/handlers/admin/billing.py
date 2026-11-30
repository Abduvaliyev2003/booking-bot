import logging
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message, PreCheckoutQuery
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.keyboards.billing import BillingCallback, plans_keyboard
from app.payments.telegram_payments import TelegramPaymentsProvider
from app.services.billing import BillingError, BillingService, make_invoice_payload
from app.utils.i18n import Translator, translator

router = Router(name="admin_billing")
logger = logging.getLogger(__name__)


def _price(amount_tiyin: int) -> str:
    som = amount_tiyin // 100
    return f"{som:,}".replace(",", " ")


def _payment_amount(amount: int, currency: str) -> str:
    return f"{amount} ⭐" if currency == "XTR" else f"{_price(amount)} so‘m"


@router.message(Command("billing"), IsBusinessAdmin())
@router.message(LocalizedText("admin_billing"), IsBusinessAdmin())
async def overview(message: Message, business: Business, session: AsyncSession, t: Translator) -> None:
    result = await BillingService(session).overview(business.id)
    plan = result["plan"]
    subscription = result["subscription"]
    end = "—"
    if subscription is not None and subscription.ends_at is not None:
        end = subscription.ends_at.astimezone(ZoneInfo(business.timezone)).strftime("%d.%m.%Y %H:%M")
    plan_rows = await BillingService(session).active_plans()
    await message.answer(t(
        "billing_overview", plan=plan.name if plan else "Free", ends_at=end,
        bookings=result["bookings"], booking_limit=plan.max_bookings if plan and plan.max_bookings is not None else "∞",
        staff=result["staff"], staff_limit=plan.max_staff if plan else 1,
        broadcasts=result["broadcasts"], broadcast_limit=plan.max_broadcasts if plan and plan.max_broadcasts is not None else "∞",
    ), reply_markup=plans_keyboard(plan_rows, t))


@router.callback_query(BillingCallback.filter(), IsBusinessAdmin())
async def billing_action(
    callback: CallbackQuery, callback_data: BillingCallback, business: Business,
    business_role: str, session: AsyncSession, t: Translator,
) -> None:
    if business_role != "owner":
        await callback.answer(t("billing_owner_only"), show_alert=True)
        return
    service = BillingService(session)
    if callback_data.action == "plans":
        plans = await service.active_plans()
        cards = [t("billing_plan_card", name=plan.name, price=_price(plan.price), stars=plan.stars_price, bookings=plan.max_bookings if plan.max_bookings is not None else "∞", staff=plan.max_staff, broadcasts=plan.max_broadcasts if plan.max_broadcasts is not None else "∞", features=", ".join(f"{key}: {value}" for key, value in plan.features.items()) or "—") for plan in plans]
        await callback.message.answer("\n\n".join(cards), reply_markup=plans_keyboard(plans, t))
        await callback.answer()
        return
    if callback_data.action == "history":
        history = await service.payment_history(business.id)
        if not history:
            await callback.message.answer(t("billing_history_empty"))
        else:
            rows = [t("billing_payment_row", date=payment.created_at.astimezone(ZoneInfo(business.timezone)).strftime("%d.%m.%Y"), plan=plan.name, amount=_payment_amount(payment.amount, payment.currency), status=t(f"payment_status_{payment.status}")) for payment, plan in history]
            await callback.message.answer(t("billing_history", rows="\n".join(rows)))
        await callback.answer()
        return
    if callback_data.action != "buy":
        await callback.answer(t("billing_stale"), show_alert=True)
        return
    payment = None
    committed = False
    service = BillingService(session)
    try:
        payment = await service.create_invoice_payment(business.id, callback_data.plan_id)
        plan = await service.plans.get(payment.plan_id)
        if plan is None:
            raise BillingError("plan_unavailable")
        await session.commit()
        committed = True
        payload = make_invoice_payload(payment.id, business.id, plan.id, callback.from_user.id)
        await TelegramPaymentsProvider().create_invoice(
            callback.bot, chat_id=callback.from_user.id, payload=payload,
            title=t("billing_invoice_title", plan=plan.name),
            description=t("billing_invoice_description", plan=plan.name),
            amount=payment.amount, currency=payment.currency,
        )
        logger.info("Telegram invoice created", extra={"business_id": business.id, "payment_id": payment.id, "amount_minor": payment.amount, "currency": payment.currency})
    except BillingError:
        await session.rollback()
        await callback.answer(t("billing_stale"), show_alert=True)
        return
    except Exception:
        if payment is not None and committed:
            try:
                await session.rollback()
                await service.fail_pending_invoice(business.id, payment.id)
                await session.commit()
            except Exception:
                await session.rollback()
                logger.exception("Could not mark unsent invoice failed", extra={"business_id": business.id, "payment_id": payment.id})
        logger.exception("Could not create Telegram invoice", extra={"business_id": business.id})
        await callback.answer(t("billing_invoice_failed"), show_alert=True)
        return
    await callback.answer()


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery, session: AsyncSession) -> None:
    language = "ru" if (query.from_user.language_code or "").lower().startswith("ru") else "uz"
    t = translator(language)
    service = BillingService(session)
    try:
        valid = await service.validate_pre_checkout(
            query.invoice_payload, query.from_user.id, query.currency, query.total_amount,
        )
    except Exception:
        logger.exception("Pre-checkout validation failed", extra={"buyer_tg_id": query.from_user.id})
        valid = False
    await query.answer(ok=valid, error_message=None if valid else t("billing_precheckout_invalid"))


@router.message(F.successful_payment)
async def successful_payment(message: Message, session: AsyncSession, bot: Bot) -> None:
    payment = message.successful_payment
    if payment is None:
        return
    try:
        applied = await TelegramPaymentsProvider().handle_success(
            session=session,
            payload=payment.invoice_payload,
            buyer_tg_id=message.from_user.id,
            currency=payment.currency,
            total_amount=payment.total_amount,
            provider_payment_id=payment.telegram_payment_charge_id,
        )
        await session.commit()
        t = translator("ru" if (message.from_user.language_code or "").lower().startswith("ru") else "uz")
        await message.answer(t("billing_payment_success" if applied else "billing_payment_duplicate"))
        logger.info("Telegram payment confirmed", extra={"buyer_tg_id": message.from_user.id, "provider_payment_id": payment.telegram_payment_charge_id, "amount_minor": payment.total_amount, "currency": payment.currency})
    except BillingError:
        await session.rollback()
        logger.exception("Telegram successful payment could not be applied", extra={"buyer_tg_id": message.from_user.id})
        await message.answer(translator("ru" if (message.from_user.language_code or "").lower().startswith("ru") else "uz")("billing_payment_support"))
    except Exception:
        await session.rollback()
        logger.exception("Unexpected error applying Telegram payment", extra={"buyer_tg_id": message.from_user.id})
        await message.answer(translator("ru" if (message.from_user.language_code or "").lower().startswith("ru") else "uz")("billing_payment_support"))
