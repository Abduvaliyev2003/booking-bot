from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business, Plan


class PlanRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_active(self) -> list[Plan]:
        return list((await self.session.scalars(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.price, Plan.id))).all())

    async def get(self, plan_id: int, *, active_only: bool = True) -> Plan | None:
        stmt = select(Plan).where(Plan.id == plan_id)
        if active_only:
            stmt = stmt.where(Plan.is_active.is_(True))
        return await self.session.scalar(stmt)

    async def free(self) -> Plan | None:
        return await self.session.scalar(select(Plan).where(Plan.name == "Free", Plan.is_active.is_(True)))

    async def for_business(self, business_id: int) -> Plan | None:
        return await self.session.scalar(select(Plan).join(Business, Business.plan_id == Plan.id).where(Business.id == business_id))
