import calendar
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession
from zoneinfo import ZoneInfo

from app.db.models import Business, Payment, Plan, Subscription
from app.repositories.payment import PaymentRepository
from app.repositories.plan import PlanRepository
from app.repositories.subscription import SubscriptionRepository
from app.repositories.booking import BookingRepository
from app.repositories.staff import StaffRepository
from app.repositories.broadcast import BroadcastRepository
from app.services.limits import subscription_expired

logger = logging.getLogger(__name__)
CURRENCY = "UZS"
STARS_CURRENCY = "XTR"
SUBSCRIPTION_MONTHS = 1


class BillingError(Exception):
    """A safe-to-display billing operation error."""


def add_months(value: datetime, months: int) -> datetime:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def make_invoice_payload(payment_id: int, business_id: int, plan_id: int, buyer_tg_id: int) -> str:
    return f"booking:{payment_id}:{business_id}:{plan_id}:{buyer_tg_id}"


def parse_invoice_payload(payload: str) -> tuple[int, int, int, int] | None:
    try:
        prefix, payment_id, business_id, plan_id, buyer_tg_id = payload.split(":")
        if prefix != "booking":
            return None
        return int(payment_id), int(business_id), int(plan_id), int(buyer_tg_id)
    except (ValueError, AttributeError):
        return None


class BillingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.payments = PaymentRepository(session)
        self.plans = PlanRepository(session)
        self.subscriptions = SubscriptionRepository(session)
        self.bookings = BookingRepository(session)
        self.staff = StaffRepository(session)
        self.broadcasts = BroadcastRepository(session)

    async def active_plans(self) -> list[Plan]:
        return await self.plans.list_active()

    async def overview(self, business_id: int) -> dict[str, object]:
        business = await self.payments.business(business_id)
        if business is None:
            raise BillingError("business_missing")
        plan = await self.plans.get(business.plan_id) if business.plan_id else None
        subscription = await self.subscriptions.current(business_id)
        zone = ZoneInfo(business.timezone)
        now = datetime.now(zone)
        month_start = datetime(now.year, now.month, 1, tzinfo=zone).astimezone(timezone.utc)
        next_month_local = add_months(datetime(now.year, now.month, 1, tzinfo=zone), 1)
        next_month = next_month_local.astimezone(timezone.utc)
        month_count = await self.bookings.monthly_booking_count(business_id, month_start, next_month)
        staff_count = await self.staff.count_active(business_id)
        broadcast_count, _daily = await self.broadcasts.counts(business_id, month_start, month_start)
        return {
            "business": business, "plan": plan, "subscription": subscription,
            "bookings": month_count, "staff": staff_count, "broadcasts": broadcast_count,
        }

    async def payment_history(self, business_id: int) -> list[tuple[Payment, Plan]]:
        return await self.payments.history(business_id)

    async def fail_pending_invoice(self, business_id: int, payment_id: int) -> None:
        payment = await self.payments.get(business_id, payment_id, lock=True)
        if payment is not None and payment.status == "pending":
            payment.status = "failed"
            await self.session.flush()

    async def superadmin_overview(self) -> tuple[list[tuple[Payment, Business, Plan]], list[tuple[str, int]], list[tuple[str, int]]]:
        now = datetime.now(ZoneInfo("Asia/Tashkent"))
        month_start = datetime(now.year, now.month, 1, tzinfo=now.tzinfo).astimezone(timezone.utc)
        return await self.payments.recent_global(month_start)

    async def create_invoice_payment(self, business_id: int, plan_id: int) -> Payment:
        business = await self.payments.business(business_id)
        plan = await self.plans.get(plan_id)
        if business is None or business.status != "active" or plan is None or plan.name == "Free" or plan.stars_price <= 0:
            raise BillingError("plan_unavailable")
        return await self.payments.create_pending(
            business_id=business_id, plan_id=plan.id, amount=plan.stars_price, currency=STARS_CURRENCY, provider="telegram_stars",
        )

    async def validate_pre_checkout(
        self, payload: str, buyer_tg_id: int, currency: str, total_amount: int,
    ) -> bool:
        parsed = parse_invoice_payload(payload)
        if parsed is None:
            return False
        payment_id, business_id, plan_id, payload_buyer = parsed
        if payload_buyer != buyer_tg_id:
            return False
        payment = await self.payments.get(business_id, payment_id)
        plan = await self.plans.get(plan_id)
        business = await self.payments.business(business_id)
        return bool(
            payment and payment.status == "pending" and payment.plan_id == plan_id
            and payment.amount == total_amount and payment.currency == currency == STARS_CURRENCY
            and plan and plan.stars_price == total_amount and business and business.status == "active"
            and await self.payments.can_manage_business(business_id, buyer_tg_id)
        )

    async def handle_telegram_success(
        self, payload: str, buyer_tg_id: int, currency: str, total_amount: int, provider_payment_id: str,
    ) -> bool:
        parsed = parse_invoice_payload(payload)
        if parsed is None:
            raise BillingError("payment_payload_invalid")
        payment_id, business_id, plan_id, payload_buyer = parsed
        if payload_buyer != buyer_tg_id:
            raise BillingError("payment_owner_invalid")
        async with self.session.begin_nested():
            await self.payments.lock_provider_id(provider_payment_id)
            existing = await self.payments.by_provider_id(provider_payment_id)
            if existing is not None:
                if existing.business_id == business_id and existing.id == payment_id and existing.status == "paid":
                    return False
                raise BillingError("payment_charge_duplicate")
            payment = await self.payments.get(business_id, payment_id, lock=True)
            plan = await self.plans.get(plan_id)
            business = await self.payments.business(business_id, lock=True)
            if (
                payment is None or payment.status != "pending" or payment.plan_id != plan_id
                or payment.amount != total_amount or payment.currency != currency or currency != STARS_CURRENCY
                # The pending payment is the immutable price snapshot accepted at pre-checkout.
                # Do not strand a charge if the admin blocks the business or changes a plan a moment later.
                or plan is None or business is None
                or not await self.payments.can_manage_business(business_id, buyer_tg_id)
            ):
                raise BillingError("payment_details_invalid")
            await self._activate_payment(payment, business, plan, provider_payment_id)
        await self.session.commit()
        logger.info("Telegram subscription payment applied", extra={
            "business_id": business_id, "payment_id": payment_id,
            "amount_minor": total_amount, "currency": currency, "provider_payment_id": provider_payment_id,
        })
        return True

    async def manual_grant(
        self, *, business_id: int, plan_id: int, months: int, amount_tiyin: int = 0,
    ) -> tuple[Subscription, Payment]:
        if months < 1 or months > 24 or amount_tiyin < 0:
            raise BillingError("manual_grant_invalid")
        async with self.session.begin_nested():
            business = await self.payments.business(business_id, lock=True)
            plan = await self.plans.get(plan_id)
            if business is None or plan is None:
                raise BillingError("business_or_plan_missing")
            payment = await self.payments.create_pending(
                business_id=business_id, plan_id=plan_id, amount=amount_tiyin,
                currency=CURRENCY, provider="manual",
            )
            charge_id = f"manual:{uuid4().hex}"
            subscription = await self._activate_payment(payment, business, plan, charge_id, months=months)
        await self.session.commit()
        logger.info("Manual subscription grant applied", extra={
            "business_id": business_id, "payment_id": payment.id, "plan_id": plan_id,
            "amount_minor": amount_tiyin, "currency": CURRENCY, "months": months, "provider_payment_id": charge_id,
        })
        return subscription, payment

    async def set_payment_status(self, business_id: int, payment_id: int, status: str) -> Payment:
        if status not in {"pending", "paid", "failed", "refunded"}:
            raise BillingError("payment_status_invalid")
        async with self.session.begin_nested():
            payment = await self.payments.get(business_id, payment_id, lock=True)
            if payment is None:
                raise BillingError("payment_missing")
            if status == "paid" and payment.status != "paid":
                business = await self.payments.business(business_id, lock=True)
                plan = await self.plans.get(payment.plan_id)
                if business is None or plan is None:
                    raise BillingError("business_or_plan_missing")
                charge_id = payment.provider_payment_id or f"manual-review:{payment.id}"
                if payment.provider_payment_id is None:
                    payment.provider = "manual"
                await self._activate_payment(payment, business, plan, charge_id)
            else:
                payment.status = status
                if status != "paid":
                    payment.paid_at = None
                await self.session.flush()
        await self.session.commit()
        logger.warning("Superadmin changed payment status", extra={
            "business_id": business_id, "payment_id": payment_id, "status": status,
            "amount_minor": payment.amount, "currency": payment.currency,
            "provider": payment.provider, "provider_payment_id": payment.provider_payment_id,
        })
        return payment

    async def _activate_payment(
        self, payment: Payment, business: Business, plan: Plan, provider_payment_id: str, *, months: int = SUBSCRIPTION_MONTHS,
    ) -> Subscription:
        now = datetime.now(timezone.utc)
        subscription = await self.subscriptions.latest_active(payment.business_id, lock=True)
        if subscription is not None and subscription.ends_at is not None and subscription_expired(subscription.ends_at, now):
            subscription.status = "expired"
            subscription = None
        if subscription is not None:
            base = max(now, subscription.ends_at) if subscription.ends_at is not None else now
            subscription.plan_id = plan.id
            subscription.ends_at = add_months(base, months)
            subscription.reminder_3d_sent = False
            subscription.reminder_1d_sent = False
            subscription.grace_notified_on = None
        else:
            subscription = await self.subscriptions.create(
                business_id=business.id, plan_id=plan.id, starts_at=now, ends_at=add_months(now, months),
            )
        await self.subscriptions.update_business_plan(business.id, plan.id)
        payment.plan_id = plan.id
        payment.subscription_id = subscription.id
        payment.provider_payment_id = provider_payment_id
        payment.status = "paid"
        payment.paid_at = now
        await self.session.flush()
        return subscription
