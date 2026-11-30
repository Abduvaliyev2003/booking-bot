from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business


class BusinessRepository:
    """Tenant discovery and status lookups."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_slug(self, slug: str) -> Business | None:
        # A slug is the only tenant identifier available on the first /start update.
        return await self.session.scalar(select(Business).where(Business.slug == slug))

    async def get_by_id(self, business_id: int) -> Business | None:
        return await self.session.scalar(select(Business).where(Business.id == business_id))
