from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import Query

from app.api.errors import APIError

MAX_PAGE_SIZE = 100


def page_values(page: int, page_size: int) -> tuple[int, int]:
    if page < 1 or not 1 <= page_size <= MAX_PAGE_SIZE:
        raise APIError("validation_error", "Pagination values are outside the allowed range", 422)
    return (page - 1) * page_size, page_size


def local_range(date_from: date, date_to: date, timezone_name: str) -> tuple[datetime, datetime]:
    if date_to < date_from:
        raise APIError("validation_error", "date_to must be on or after date_from", 422)
    if (date_to - date_from).days >= 366:
        raise APIError("validation_error", "Date range cannot exceed 366 days", 422)
    zone = ZoneInfo(timezone_name)
    return datetime.combine(date_from, time.min, zone).astimezone(timezone.utc), datetime.combine(date_to + timedelta(days=1), time.min, zone).astimezone(timezone.utc)


def audit(logger, actor_id: int, business_id: int, action: str, object_id: int | None = None) -> None:
    logger.info("Business admin action", extra={"actor_tg_id": actor_id, "business_id": business_id, "action": action, "object_id": object_id})
