from datetime import datetime, timezone

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business, BusinessUser, Payment, Plan, Subscription


class PaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_pending(self, *, business_id: int, plan_id: int, amount: int, currency: str, provider: str) -> Payment:
        row = Payment(business_id=business_id, plan_id=plan_id, amount=amount, currency=currency, provider=provider, status="pending")
        self.session.add(row)
        await self.session.flush()
        return row

    async def get(self, business_id: int, payment_id: int, *, lock: bool = False) -> Payment | None:
        stmt = select(Payment).where(Payment.business_id == business_id, Payment.id == payment_id)
        if lock:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def by_provider_id(self, provider_payment_id: str) -> Payment | None:
        return await self.session.scalar(select(Payment).where(Payment.provider_payment_id == provider_payment_id))

    async def lock_provider_id(self, provider_payment_id: str) -> None:
        await self.session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:charge_id, 0))"), {"charge_id": f"payment-charge:{provider_payment_id}"})

    async def business(self, business_id: int, *, lock: bool = False) -> Business | None:
        stmt = select(Business).where(Business.id == business_id)
        if lock:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def can_manage_business(self, business_id: int, tg_id: int) -> bool:
        return await self.session.scalar(select(Business.id).outerjoin(
            BusinessUser, (BusinessUser.business_id == Business.id) & (BusinessUser.tg_id == tg_id),
        ).where(
            Business.id == business_id,
            ((Business.owner_tg_id == tg_id) | ((BusinessUser.tg_id == tg_id) & BusinessUser.role.in_({"owner", "admin"}))),
        )) is not None

    async def history(self, business_id: int, limit: int = 10) -> list[tuple[Payment, Plan]]:
        stmt = select(Payment, Plan).join(Plan, Plan.id == Payment.plan_id).where(
            Payment.business_id == business_id,
        ).order_by(Payment.created_at.desc(), Payment.id.desc()).limit(limit)
        return list((await self.session.execute(stmt)).all())

    async def recent_global(self, since: datetime, limit: int = 20) -> tuple[list[tuple[Payment, Business, Plan]], list[tuple[str, int]], list[tuple[str, int]]]:
        recent = select(Payment, Business, Plan).join(Business, Business.id == Payment.business_id).join(Plan, Plan.id == Payment.plan_id).order_by(Payment.created_at.desc()).limit(limit)
        rows = list((await self.session.execute(recent)).all())
        revenue_stmt = select(Payment.currency, func.sum(Payment.amount)).where(
            Payment.status == "paid", Payment.paid_at >= since,
        ).group_by(Payment.currency)
        revenue = [(str(currency), int(amount)) for currency, amount in (await self.session.execute(revenue_stmt)).all()]
        per_plan_stmt = select(Plan.name, func.count(Business.id)).outerjoin(Business, Business.plan_id == Plan.id).group_by(Plan.id).order_by(Plan.price)
        per_plan = [(str(name), int(count)) for name, count in (await self.session.execute(per_plan_stmt)).all()]
        return rows, revenue, per_plan

    async def update_status(self, payment: Payment, status: str) -> None:
        payment.status = status
        if status == "paid" and payment.paid_at is None:
            payment.paid_at = datetime.now(timezone.utc)
        await self.session.flush()

