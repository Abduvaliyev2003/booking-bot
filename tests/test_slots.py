from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.services.slots import TimeRange, get_free_slots, merge_staff_slots


DAY = date(2026, 1, 5)
UTC = timezone.utc
NOW = datetime(2026, 1, 4, 12, tzinfo=UTC)


def slots(start: time, end: time, duration: int, **kwargs) -> list[datetime]:
    return get_free_slots(DAY, duration, [(start, end)], tz="UTC", now=NOW, **kwargs)


def test_ordinary_workday_slots_fit_duration() -> None:
    result = slots(time(9), time(10), 30, step_min=30)
    assert result == [datetime(2026, 1, 5, 9, tzinfo=UTC), datetime(2026, 1, 5, 9, 30, tzinfo=UTC)]


def test_busy_interval_in_middle_removes_overlapping_slots() -> None:
    busy = [TimeRange(datetime(2026, 1, 5, 9, 20, tzinfo=UTC), datetime(2026, 1, 5, 9, 40, tzinfo=UTC))]
    result = slots(time(9), time(10), 15, step_min=15, busy_intervals=busy)
    assert [item.strftime("%H:%M") for item in result] == ["09:00", "09:45"]


def test_service_that_does_not_fit_is_omitted() -> None:
    assert slots(time(9), time(9, 20), 30) == []


def test_day_off_returns_no_slots() -> None:
    assert slots(time(9), time(17), 30, day_off=True) == []


def test_today_skips_past_and_enforces_thirty_minute_lead() -> None:
    now = datetime(2026, 1, 5, 9, 10, tzinfo=UTC)
    result = get_free_slots(DAY, 15, [(time(9), time(10))], tz="UTC", now=now, step_min=15)
    assert [item.strftime("%H:%M") for item in result] == ["09:45"]


def test_no_working_period_returns_empty() -> None:
    assert get_free_slots(DAY, 30, [], tz="UTC", now=NOW) == []


def test_near_midnight_service_must_fit_before_midnight() -> None:
    result = get_free_slots(DAY, 30, [(time(23), time(23, 59))], tz="UTC", now=NOW, step_min=15)
    assert result == [datetime(2026, 1, 5, 23, tzinfo=UTC), datetime(2026, 1, 5, 23, 15, tzinfo=UTC)]


def test_busy_interval_touching_endpoint_does_not_overlap() -> None:
    busy = [TimeRange(datetime(2026, 1, 5, 9, 30, tzinfo=UTC), datetime(2026, 1, 5, 10, tzinfo=UTC))]
    result = slots(time(9), time(10), 30, step_min=30, busy_intervals=busy)
    assert result == [datetime(2026, 1, 5, 9, tzinfo=UTC)]


def test_dst_gap_time_is_not_generated() -> None:
    spring_day = date(2026, 3, 29)
    result = get_free_slots(
        spring_day, 30, [(time(1), time(4))], tz="Europe/Berlin",
        now=datetime(2026, 3, 28, tzinfo=UTC), step_min=30,
    )
    assert all(item.astimezone(ZoneInfo("Europe/Berlin")).hour != 2 for item in result)


def test_multiple_staff_slots_merge_and_assign_one_staff() -> None:
    nine = datetime(2026, 1, 5, 9, tzinfo=UTC)
    ten = nine + timedelta(hours=1)
    assert merge_staff_slots({7: [nine, ten], 3: [nine]}) == [(nine, 3), (ten, 7)]


def test_invalid_duration_or_step_raises() -> None:
    with pytest.raises(ValueError):
        slots(time(9), time(17), 0)
    with pytest.raises(ValueError):
        slots(time(9), time(17), 30, step_min=0)
