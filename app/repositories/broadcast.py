from datetime import datetime

from sqlalchemy import func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Broadcast, BroadcastRecipient, Business, Customer, Plan


class BroadcastRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def plan_for_business(self, business_id: int) -> Plan | None:
        return await self.session.scalar(select(Plan).join(Business, Business.plan_id == Plan.id).where(Business.id == business_id))

    async def counts(self, business_id: int, month_start: datetime, day_start: datetime) -> tuple[int, int]:
        month = await self.session.scalar(select(func.count(Broadcast.id)).where(Broadcast.business_id == business_id, Broadcast.created_at >= month_start)) or 0
        day = await self.session.scalar(select(func.count(Broadcast.id)).where(Broadcast.business_id == business_id, Broadcast.created_at >= day_start)) or 0
        return int(month), int(day)

    async def create(self, business_id: int, message: str, photo_file_id: str | None, language: str) -> Broadcast:
        row = Broadcast(business_id=business_id, message=message, photo_file_id=photo_file_id, language=language, status="pending")
        self.session.add(row)
        await self.session.flush()
        return row

    async def broadcast(self, business_id: int, broadcast_id: int) -> Broadcast | None:
        return await self.session.scalar(select(Broadcast).where(Broadcast.business_id == business_id, Broadcast.id == broadcast_id))

    async def enqueue_recipients(self, business_id: int, broadcast_id: int) -> int:
        stmt = insert(BroadcastRecipient).from_select(
            ["business_id", "broadcast_id", "customer_id", "status"],
            select(Customer.business_id, literal(broadcast_id), Customer.id, literal("pending")).where(Customer.business_id == business_id, Customer.is_active.is_(True)),
        ).on_conflict_do_nothing(constraint="uq_broadcast_recipient")
        result = await self.session.execute(stmt)
        return result.rowcount or 0

    async def pending_recipients(self, business_id: int, broadcast_id: int, limit: int = 100) -> list[tuple[BroadcastRecipient, Customer]]:
        stmt = (select(BroadcastRecipient, Customer).join(Customer, (Customer.business_id == BroadcastRecipient.business_id) & (Customer.id == BroadcastRecipient.customer_id))
            .where(BroadcastRecipient.business_id == business_id, BroadcastRecipient.broadcast_id == broadcast_id, BroadcastRecipient.status == "pending")
            .order_by(BroadcastRecipient.id).limit(limit).with_for_update(of=BroadcastRecipient, skip_locked=True))
        return list((await self.session.execute(stmt)).all())

    async def recipient_status(self, business_id: int, recipient_id: int, status: str, at: datetime | None = None) -> None:
        await self.session.execute(update(BroadcastRecipient).where(BroadcastRecipient.business_id == business_id, BroadcastRecipient.id == recipient_id).values(status=status, sent_at=at))

    async def deactivate_customer(self, business_id: int, customer_id: int) -> None:
        await self.session.execute(update(Customer).where(Customer.business_id == business_id, Customer.id == customer_id).values(is_active=False))

    async def progress(self, business_id: int, broadcast_id: int, delivered: int, failed: int, finished_at: datetime | None = None) -> None:
        await self.session.execute(update(Broadcast).where(Broadcast.business_id == business_id, Broadcast.id == broadcast_id).values(delivered_count=Broadcast.delivered_count + delivered, failed_count=Broadcast.failed_count + failed, status="sent" if finished_at else "sending", finished_at=finished_at))

    async def pending_broadcasts(self, limit: int = 100) -> list[tuple[int, int]]:
        rows = await self.session.execute(select(Broadcast.business_id, Broadcast.id).where(Broadcast.status.in_({"pending", "sending"})).order_by(Broadcast.created_at).limit(limit))
        return [(int(business_id), int(broadcast_id)) for business_id, broadcast_id in rows]
