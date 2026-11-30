from datetime import datetime, timedelta

from app.db.models import Plan

DEFAULT_FREE_MAX_BOOKINGS = 50
DEFAULT_FREE_MAX_STAFF = 1
DEFAULT_FREE_MAX_BROADCASTS = 1
MAX_BROADCASTS_PER_DAY = 2
SUBSCRIPTION_GRACE_DAYS = 3


def subscription_in_grace(ends_at: datetime, now: datetime) -> bool:
    return ends_at <= now <= ends_at + timedelta(days=SUBSCRIPTION_GRACE_DAYS)


def subscription_expired(ends_at: datetime, now: datetime) -> bool:
    return ends_at + timedelta(days=SUBSCRIPTION_GRACE_DAYS) < now


def should_downgrade_to_free(has_other_active_subscription: bool) -> bool:
    return not has_other_active_subscription


def can_create_booking(plan: Plan | None, monthly_count: int) -> bool:
    cap = plan.max_bookings if plan else DEFAULT_FREE_MAX_BOOKINGS
    return cap is None or monthly_count < cap


def can_add_staff(plan: Plan | None, active_staff_count: int) -> bool:
    cap = plan.max_staff if plan else DEFAULT_FREE_MAX_STAFF
    return active_staff_count < cap


def can_broadcast(plan: Plan | None, monthly_count: int) -> bool:
    cap = plan.max_broadcasts if plan else DEFAULT_FREE_MAX_BROADCASTS
    return cap is None or monthly_count < cap
