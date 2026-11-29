from datetime import date, datetime, time

import pytest

from app.services.slots import TimeRange, calculate_slots


def test_slots_fit_working_hours_and_duration() -> None:
    slots = calculate_slots(day=date(2026, 1, 5), start_time=time(9), end_time=time(10), duration_min=30, step_min=30)
    assert slots == [datetime(2026, 1, 5, 9), datetime(2026, 1, 5, 9, 30)]


def test_busy_interval_blocks_overlapping_slots() -> None:
    busy = [TimeRange(datetime(2026, 1, 5, 9, 20), datetime(2026, 1, 5, 9, 40))]
    slots = calculate_slots(day=date(2026, 1, 5), start_time=time(9), end_time=time(10), duration_min=15, step_min=15, busy_ranges=busy)
    assert slots == [datetime(2026, 1, 5, 9), datetime(2026, 1, 5, 9, 45)]


def test_day_off_has_no_slots() -> None:
    assert calculate_slots(day=date(2026, 1, 5), start_time=time(9), end_time=time(17), duration_min=30, is_day_off=True) == []


def test_invalid_duration_raises() -> None:
    with pytest.raises(ValueError):
        calculate_slots(day=date(2026, 1, 5), start_time=time(9), end_time=time(17), duration_min=0)
