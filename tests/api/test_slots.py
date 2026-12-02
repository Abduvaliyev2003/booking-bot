from datetime import date, datetime, timezone
from types import SimpleNamespace
import pytest

from app.services.booking import BookingService
from tests.api.helpers import api_client


@pytest.mark.asyncio
async def test_slots_are_returned_with_business_timezone_offset(monkeypatch) -> None:
    async def owned_service(_self, business_id, service_id):
        assert (business_id, service_id) == (7, 3)
        return object()

    async def owned_staff(_self, business_id, staff_id, service_id):
        assert (business_id, staff_id, service_id) == (7, 9, 3)
        return object()

    async def available(_self, business_id, service_id, day, *, staff_id=None, now=None):
        assert (business_id, service_id, day, staff_id) == (7, 3, date(2026, 12, 3), 9)
        return [(datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc), SimpleNamespace(id=9))]

    monkeypatch.setattr(BookingService, "service", owned_service)
    monkeypatch.setattr(BookingService, "staff", owned_staff)
    monkeypatch.setattr(BookingService, "available_slots", available)
    client = api_client()
    response = await client.get("/api/slots?service_id=3&staff_id=9&date=2026-12-03")
    await client.aclose()
    assert response.status_code == 200
    assert response.json() == {"slots": [{"start": "2026-12-03T09:00:00+05:00", "staff_id": 9}]}


@pytest.mark.asyncio
async def test_available_dates_omit_days_without_slots(monkeypatch) -> None:
    # Returning no slots is enough to check that the endpoint doesn't advertise empty days.
    async def owned_service(_self, *_args, **_kwargs):
        return object()

    async def no_slots(_self, *_args, **_kwargs):
        return []

    monkeypatch.setattr(BookingService, "service", owned_service)
    monkeypatch.setattr(BookingService, "available_slots", no_slots)
    client = api_client()
    response = await client.get("/api/available-dates?service_id=3")
    await client.aclose()
    assert response.status_code == 200
    assert response.json() == {"dates": []}
