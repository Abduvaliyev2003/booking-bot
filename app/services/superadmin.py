from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.superadmin import SuperAdminRepository


class SuperAdminService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = SuperAdminRepository(session)

    async def stats(self, timezone_name: str = "Asia/Tashkent") -> dict[str, int]:
        now = datetime.now(ZoneInfo(timezone_name))
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        tomorrow = today + timedelta(days=1)
        month = today.replace(day=1)
        return await self.repo.stats(today.astimezone(timezone.utc), tomorrow.astimezone(timezone.utc), month.astimezone(timezone.utc))
