from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business, Customer, Plan, Subscription


class SubscriptionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def current(self, business_id: int, *, lock: bool = False) -> Subscription | None:
        now = datetime.now(timezone.utc)
        stmt = select(Subscription).where(
            Subscription.business_id == business_id,
            Subscription.status == "active",
            (Subscription.ends_at.is_(None)) | (Subscription.ends_at >= now - timedelta(days=3)),
        ).order_by(Subscription.created_at.desc(), Subscription.id.desc()).limit(1)
        if lock:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def latest_active(self, business_id: int, *, lock: bool = False) -> Subscription | None:
        stmt = select(Subscription).where(
            Subscription.business_id == business_id, Subscription.status == "active",
        ).order_by(Subscription.created_at.desc(), Subscription.id.desc()).limit(1)
        if lock:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def create(self, *, business_id: int, plan_id: int, starts_at: datetime, ends_at: datetime) -> Subscription:
        row = Subscription(business_id=business_id, plan_id=plan_id, starts_at=starts_at, ends_at=ends_at, status="active")
        self.session.add(row)
        await self.session.flush()
        return row

    async def update_business_plan(self, business_id: int, plan_id: int) -> bool:
        result = await self.session.execute(update(Business).where(Business.id == business_id).values(plan_id=plan_id))
        return bool(result.rowcount)

    async def lifecycle_rows(self, due_before: datetime, limit: int = 250) -> list[tuple[Subscription, Business, Plan]]:
        stmt = (select(Subscription, Business, Plan).join(Business, Business.id == Subscription.business_id)
            .join(Plan, Plan.id == Subscription.plan_id)
            .where(Subscription.status == "active", Subscription.ends_at.is_not(None), Subscription.ends_at <= due_before)
            .order_by(Subscription.ends_at).limit(limit).with_for_update(of=Subscription, skip_locked=True))
        return list((await self.session.execute(stmt)).all())

    async def downgrade_if_last_paid(self, subscription: Subscription, business_id: int, free_plan_id: int, now: datetime) -> None:
        another = await self.session.scalar(select(Subscription.id).where(
            Subscription.business_id == business_id, Subscription.id != subscription.id,
            Subscription.status == "active",
            (Subscription.ends_at.is_(None)) | (Subscription.ends_at >= now - timedelta(days=3)),
        ).limit(1))
        if another is None:
            await self.update_business_plan(business_id, free_plan_id)

    async def mark_expired(self, business_id: int, subscription_id: int) -> None:
        await self.session.execute(update(Subscription).where(
            Subscription.business_id == business_id, Subscription.id == subscription_id,
            Subscription.status == "active",
        ).values(status="expired"))

    async def owner_language(self, business_id: int, owner_tg_id: int) -> str:
        value = await self.session.scalar(select(Customer.language).where(
            Customer.business_id == business_id, Customer.tg_id == owner_tg_id,
        ))
        return value if value in {"uz", "ru"} else "uz"

    async def update_notice_flag(self, business_id: int, subscription_id: int, flag: str, value: object) -> None:
        allowed = {"reminder_3d_sent", "reminder_1d_sent", "grace_notified_on"}
        if flag not in allowed:
            raise ValueError("invalid_subscription_flag")
        await self.session.execute(update(Subscription).where(
            Subscription.business_id == business_id, Subscription.id == subscription_id,
        ).values({flag: value}))

    async def list_for_business(self, business_id: int, limit: int = 10) -> list[tuple[Subscription, Plan]]:
        stmt = (select(Subscription, Plan).join(Plan, Plan.id == Subscription.plan_id)
            .where(Subscription.business_id == business_id).order_by(Subscription.created_at.desc()).limit(limit))
        return list((await self.session.execute(stmt)).all())
