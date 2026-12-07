from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business, BusinessUser


class BusinessUserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def role_for(self, business_id: int, tg_id: int) -> str | None:
        return await self.session.scalar(select(BusinessUser.role).where(
            BusinessUser.business_id == business_id,
            BusinessUser.tg_id == tg_id,
        ))

    async def owner_has_business(self, tg_id: int) -> bool:
        query = select(Business.id).outerjoin(
            BusinessUser,
            and_(BusinessUser.business_id == Business.id, BusinessUser.tg_id == tg_id),
        ).where(or_(Business.owner_tg_id == tg_id, and_(BusinessUser.tg_id == tg_id, BusinessUser.role == "owner")))
        return await self.session.scalar(query) is not None

    async def businesses_for_user(self, tg_id: int) -> list[Business]:
        query = select(Business).outerjoin(
            BusinessUser,
            and_(BusinessUser.business_id == Business.id, BusinessUser.tg_id == tg_id),
        ).where(
            Business.status == "active",
            or_(Business.owner_tg_id == tg_id, and_(BusinessUser.tg_id == tg_id, BusinessUser.role.in_(("owner", "admin")))),
        ).order_by(Business.id)
        return list((await self.session.scalars(query)).all())

    async def add_owner(self, business_id: int, tg_id: int) -> BusinessUser:
        user = BusinessUser(business_id=business_id, tg_id=tg_id, role="owner")
        self.session.add(user)
        await self.session.flush()
        return user
