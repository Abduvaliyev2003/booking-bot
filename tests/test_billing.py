from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services.billing import BillingError, BillingService, add_months
from app.services.limits import (
    can_add_staff,
    can_broadcast,
    can_create_booking,
    should_downgrade_to_free,
    subscription_expired,
    subscription_in_grace,
)


class _NestedTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


class _Session:
    def begin_nested(self):
        return _NestedTransaction()

    async def flush(self):
        return None

    async def commit(self):
        return None


class _Payments:
    def __init__(self, payment, business):
        self.payment = payment
        self.business_row = business
        self.charge_id = None

    async def lock_provider_id(self, _provider_id):
        return None

    async def by_provider_id(self, provider_payment_id):
        return self.payment if self.payment.provider_payment_id == provider_payment_id else None

    async def get(self, business_id, payment_id, lock=False):
        if (business_id, payment_id) == (self.payment.business_id, self.payment.id):
            return self.payment
        return None

    async def business(self, business_id, lock=False):
        return self.business_row if business_id == self.business_row.id else None

    async def can_manage_business(self, _business_id, _tg_id):
        return True


class _Plans:
    def __init__(self, plan):
        self.plan = plan

    async def get(self, plan_id, active_only=True):
        return self.plan if self.plan.id == plan_id else None


class _Subscriptions:
    def __init__(self, existing=None):
        self.subscription = existing
        self.created = []

    async def latest_active(self, _business_id, lock=False):
        return self.subscription

    async def create(self, **kwargs):
        row = SimpleNamespace(id=20, **kwargs, status="active", reminder_3d_sent=False, reminder_1d_sent=False, grace_notified_on=None)
        self.created.append(row)
        self.subscription = row
        return row

    async def update_business_plan(self, _business_id, plan_id):
        self.business.plan_id = plan_id
        return True


def _service(existing_subscription=None):
    now = datetime.now(timezone.utc)
    payment = SimpleNamespace(
        id=8, business_id=4, plan_id=3, amount=650, currency="XTR", status="pending",
        provider="telegram_stars", provider_payment_id=None, paid_at=None, subscription_id=None,
    )
    business = SimpleNamespace(id=4, owner_tg_id=90, status="active", plan_id=1)
    plan = SimpleNamespace(id=3, name="Standard", price=9_900_000, stars_price=650, is_active=True)
    session = _Session()
    service = BillingService(session)
    service.payments = _Payments(payment, business)
    service.plans = _Plans(plan)
    service.subscriptions = _Subscriptions(existing_subscription)
    service.subscriptions.business = business
    return service, payment, business, plan, now


@pytest.mark.asyncio
async def test_telegram_payment_activates_plan_and_is_idempotent() -> None:
    service, payment, business, _plan, _now = _service()
    args = ("booking:8:4:3:90", 90, "XTR", 650, "charge-123")
    assert await service.handle_telegram_success(*args) is True
    assert payment.status == "paid"
    assert payment.provider_payment_id == "charge-123"
    assert payment.subscription_id == 20
    assert business.plan_id == 3
    assert await service.handle_telegram_success(*args) is False
    assert len(service.subscriptions.created) == 1


@pytest.mark.asyncio
async def test_wrong_invoice_amount_is_rejected_without_entitlement() -> None:
    service, payment, business, _plan, _now = _service()
    with pytest.raises(BillingError, match="payment_details_invalid"):
        await service.handle_telegram_success("booking:8:4:3:90", 90, "XTR", 649, "charge-123")
    assert payment.status == "pending"
    assert business.plan_id == 1


@pytest.mark.asyncio
async def test_precheckout_uses_server_amount_and_invoice_owner() -> None:
    service, _payment, _business, _plan, _now = _service()
    payload = "booking:8:4:3:90"
    assert await service.validate_pre_checkout(payload, 90, "XTR", 650)
    assert not await service.validate_pre_checkout(payload, 90, "XTR", 651)
    assert not await service.validate_pre_checkout(payload, 91, "XTR", 650)
    assert not await service.validate_pre_checkout(payload, 90, "UZS", 650)


@pytest.mark.asyncio
async def test_payment_extends_existing_active_subscription() -> None:
    start = datetime(2026, 11, 30, tzinfo=timezone.utc)
    existing = SimpleNamespace(
        id=11, business_id=4, plan_id=2, starts_at=start,
        ends_at=datetime(2027, 1, 31, tzinfo=timezone.utc),
        reminder_3d_sent=True, reminder_1d_sent=True, grace_notified_on=None,
    )
    service, payment, business, _plan, _now = _service(existing)
    assert await service.handle_telegram_success("booking:8:4:3:90", 90, "XTR", 650, "charge-456") is True
    assert not service.subscriptions.created
    assert existing.plan_id == 3
    assert existing.ends_at == datetime(2027, 2, 28, tzinfo=timezone.utc)
    assert existing.reminder_3d_sent is False
    assert payment.subscription_id == existing.id
    assert business.plan_id == 3


def test_calendar_month_and_grace_boundaries() -> None:
    assert add_months(datetime(2027, 1, 31, tzinfo=timezone.utc), 1) == datetime(2027, 2, 28, tzinfo=timezone.utc)
    end = datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert subscription_in_grace(end, end)
    assert subscription_in_grace(end, datetime(2026, 12, 4, tzinfo=timezone.utc))
    assert not subscription_expired(end, datetime(2026, 12, 4, tzinfo=timezone.utc))
    assert subscription_expired(end, datetime(2026, 12, 4, 0, 0, 1, tzinfo=timezone.utc))
    assert should_downgrade_to_free(False)
    assert not should_downgrade_to_free(True)


def test_plan_limits_block_only_new_capacity() -> None:
    free = SimpleNamespace(max_bookings=50, max_staff=1, max_broadcasts=1)
    pro = SimpleNamespace(max_bookings=5000, max_staff=20, max_broadcasts=20)
    assert can_create_booking(free, 49)
    assert not can_create_booking(free, 50)
    assert can_add_staff(free, 0)
    assert not can_add_staff(free, 1)
    assert can_broadcast(pro, 19)
    assert not can_broadcast(pro, 20)
    assert can_create_booking(None, 49)
    assert not can_create_booking(None, 50)
