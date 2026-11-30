from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.broadcast import BroadcastRepository

FREE_BROADCASTS_PER_MONTH = 1
MAX_BROADCASTS_PER_DAY = 2
MAX_BROADCAST_TEXT_LENGTH = 3000


def check_broadcast_limits(*, plan_name: str | None, monthly_count: int, daily_count: int) -> None:
    if daily_count >= MAX_BROADCASTS_PER_DAY or (
        plan_name is not None and plan_name.lower() == "free" and monthly_count >= FREE_BROADCASTS_PER_MONTH
    ):
        raise BroadcastLimitError


class BroadcastLimitError(Exception):
    pass


class BroadcastService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = BroadcastRepository(session)

    async def create(self, business_id: int, text: str, photo_file_id: str | None, timezone_name: str, language: str = "uz") -> int:
        body = text.strip()
        if len(body) > MAX_BROADCAST_TEXT_LENGTH:
            raise ValueError("broadcast_too_long")
        zone = ZoneInfo(timezone_name)
        now = datetime.now(zone)
        month_start = datetime(now.year, now.month, 1, tzinfo=zone).astimezone(timezone.utc)
        day_start = datetime(now.year, now.month, now.day, tzinfo=zone).astimezone(timezone.utc)
        await self.session.execute(__import__("sqlalchemy").text("SELECT pg_advisory_xact_lock(:key)"), {"key": business_id})
        plan = await self.repo.plan_name(business_id)
        monthly, daily = await self.repo.counts(business_id, month_start, day_start)
        check_broadcast_limits(plan_name=plan, monthly_count=monthly, daily_count=daily)
        if not body and not photo_file_id:
            raise ValueError("broadcast_empty")
        row = await self.repo.create(business_id, body, photo_file_id, language if language in {"uz", "ru"} else "uz")
        return row.id
