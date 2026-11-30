from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business, Plan


class BusinessRepository:
    """Tenant discovery and status lookups."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_slug(self, slug: str) -> Business | None:
        # A slug is the only tenant identifier available on the first /start update.
        return await self.session.scalar(select(Business).where(Business.slug == slug))

    async def get_by_id(self, business_id: int) -> Business | None:
        return await self.session.scalar(select(Business).where(Business.id == business_id))

    async def get_free_plan(self) -> Plan | None:
        return await self.session.scalar(select(Plan).where(Plan.name == "Free", Plan.is_active.is_(True)))

    async def plan_for_business(self, business_id: int) -> Plan | None:
        query = select(Plan).join(Business, Business.plan_id == Plan.id).where(Business.id == business_id)
        return await self.session.scalar(query)

    async def slug_exists(self, slug: str) -> bool:
        return await self.session.scalar(select(Business.id).where(Business.slug == slug)) is not None

    async def lock_registration(self, tg_id: int) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": f"register-owner:{tg_id}"},
        )

    async def lock_slug(self, slug: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": f"register-slug:{slug}"},
        )

    async def create(self, *, name: str, owner_tg_id: int, phone: str, timezone_name: str, slug: str, plan_id: int) -> Business:
        business = Business(
            name=name, owner_tg_id=owner_tg_id, phone=phone, timezone=timezone_name,
            slug=slug, plan_id=plan_id, status="active",
        )
        self.session.add(business)
        await self.session.flush()
        return business
