"""Pure availability calculations; all returned datetimes are UTC-aware."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Iterable, Sequence
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class TimeRange:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class WorkingPeriod:
    start_time: time
    end_time: time


def _period_parts(period: WorkingPeriod | tuple[time, time] | object) -> tuple[time, time]:
    if isinstance(period, tuple):
        return period
    return getattr(period, "start_time"), getattr(period, "end_time")


def _interval_parts(interval: TimeRange | tuple[datetime, datetime] | object) -> tuple[datetime, datetime]:
    if isinstance(interval, tuple):
        return interval
    return getattr(interval, "start"), getattr(interval, "end")


def _period_list(
    periods: Sequence[WorkingPeriod | tuple[time, time] | object] | WorkingPeriod | tuple[time, time] | object,
) -> list[WorkingPeriod | tuple[time, time] | object]:
    if isinstance(periods, WorkingPeriod) or hasattr(periods, "start_time"):
        return [periods]
    if isinstance(periods, (tuple, list)) and len(periods) == 2 and all(isinstance(item, time) for item in periods):
        return [periods]
    return list(periods)


def _interval_list(
    intervals: Iterable[TimeRange | tuple[datetime, datetime] | object] | TimeRange | tuple[datetime, datetime],
) -> list[TimeRange | tuple[datetime, datetime] | object]:
    if isinstance(intervals, TimeRange) or (
        isinstance(intervals, (tuple, list)) and len(intervals) == 2 and all(isinstance(item, datetime) for item in intervals)
    ):
        return [intervals]
    return list(intervals)


def _valid_local_instants(value: datetime, zone: tzinfo) -> list[datetime]:
    """Resolve a local wall time, rejecting DST gaps and returning both folds."""
    result: list[datetime] = []
    for fold in (0, 1):
        aware = value.replace(tzinfo=zone, fold=fold)
        utc_value = aware.astimezone(timezone.utc)
        round_trip = utc_value.astimezone(zone)
        if round_trip.replace(tzinfo=None) == value and round_trip.fold == fold:
            if utc_value not in result:
                result.append(utc_value)
    return result


def get_free_slots(
    date: date,
    service_duration_min: int,
    working_hours: Sequence[WorkingPeriod | tuple[time, time] | object] | WorkingPeriod | tuple[time, time] | object,
    busy_intervals: Iterable[TimeRange | tuple[datetime, datetime] | object] | TimeRange | tuple[datetime, datetime] = (),
    day_off: bool = False,
    tz: tzinfo | str = "UTC",
    step_min: int = 15,
    now: datetime | None = None,
) -> list[datetime]:
    """Generate valid starts on a local date and return them as UTC datetimes.

    Busy intervals can be UTC-aware (recommended) or local-naive. Local-naive
    intervals are interpreted in ``tz`` for compatibility with simple callers.
    A slot must fit in one working period and be at least 30 minutes ahead.
    """
    if service_duration_min <= 0 or step_min <= 0:
        raise ValueError("duration and step must be positive")
    zone = ZoneInfo(tz) if isinstance(tz, str) else tz
    if day_off:
        return []
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=zone)
    current_utc = current.astimezone(timezone.utc)
    earliest = current_utc + timedelta(minutes=30)
    busy: list[tuple[datetime, datetime]] = []
    for interval in _interval_list(busy_intervals):
        start, end = _interval_parts(interval)
        if start.tzinfo is None:
            start = start.replace(tzinfo=zone).astimezone(timezone.utc)
        else:
            start = start.astimezone(timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=zone).astimezone(timezone.utc)
        else:
            end = end.astimezone(timezone.utc)
        busy.append((start, end))

    duration = timedelta(minutes=service_duration_min)
    step = timedelta(minutes=step_min)
    slots: set[datetime] = set()
    for period in _period_list(working_hours):
        opens, closes = _period_parts(period)
        if closes <= opens:
            continue
        local_start = datetime.combine(date, opens.replace(tzinfo=None))
        local_close = datetime.combine(date, closes.replace(tzinfo=None))
        candidate = local_start
        while candidate + duration <= local_close:
            local_end = candidate + duration
            for start_utc in _valid_local_instants(candidate, zone):
                for end_utc in _valid_local_instants(local_end, zone):
                    if end_utc - start_utc != duration or start_utc < earliest:
                        continue
                    if all(start_utc >= busy_end or end_utc <= busy_start for busy_start, busy_end in busy):
                        slots.add(start_utc)
            candidate += step
    return sorted(slots)


def merge_staff_slots(staff_slots: dict[int, Iterable[datetime]]) -> list[tuple[datetime, int]]:
    """Union availability across staff and select one provider per start time."""
    selected: dict[datetime, int] = {}
    for staff_id in sorted(staff_slots):
        for instant in staff_slots[staff_id]:
            selected.setdefault(instant, staff_id)
    return sorted(((instant, staff_id) for instant, staff_id in selected.items()), key=lambda item: item[0])


def calculate_slots(
    *, day: date, start_time: time, end_time: time, duration_min: int,
    busy_ranges: Iterable[TimeRange] = (), is_day_off: bool = False,
    step_min: int = 15,
) -> list[datetime]:
    """Compatibility wrapper returning naive local datetimes for prior callers."""
    zone = timezone.utc
    starts = get_free_slots(
        day, duration_min, [(start_time, end_time)], busy_ranges,
        is_day_off, zone, step_min, now=datetime.min.replace(tzinfo=zone),
    )
    return [value.astimezone(zone).replace(tzinfo=None) for value in starts]
