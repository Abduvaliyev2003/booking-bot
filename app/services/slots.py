from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterable


@dataclass(frozen=True)
class TimeRange:
    start: datetime
    end: datetime


def calculate_slots(
    *, day: date, start_time: time, end_time: time, duration_min: int,
    busy_ranges: Iterable[TimeRange] = (), is_day_off: bool = False,
    step_min: int = 15,
) -> list[datetime]:
    """Return naive local start times that fit wholly inside working hours."""
    if duration_min <= 0 or step_min <= 0:
        raise ValueError("duration_min and step_min must be positive")
    if end_time <= start_time:
        raise ValueError("working hours must end after they start")
    if is_day_off:
        return []

    opening = datetime.combine(day, start_time)
    closing = datetime.combine(day, end_time)
    duration = timedelta(minutes=duration_min)
    step = timedelta(minutes=step_min)
    busy = tuple(busy_ranges)
    slots: list[datetime] = []
    candidate = opening
    while candidate + duration <= closing:
        candidate_end = candidate + duration
        if all(candidate_end <= interval.start or candidate >= interval.end for interval in busy):
            slots.append(candidate)
        candidate += step
    return slots
