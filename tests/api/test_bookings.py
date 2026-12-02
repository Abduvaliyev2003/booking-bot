import pytest

from app.services.booking import BookingConflictError, BookingLimitReachedError, BookingService
from app.api.main import app
from tests.api.helpers import api_client, model_rows


@pytest.mark.asyncio
async def test_create_booking_returns_201_and_notifies_business(monkeypatch) -> None:
    booking, service_row, staff = model_rows()

    async def create(_self, **kwargs):
        assert kwargs["business_id"] == 7
        assert kwargs["customer_id"] == 17
        assert kwargs["service_id"] == 3
        assert kwargs["staff_id"] == 9
        return booking, staff, service_row

    async def recipients(_self, business_id):
        assert business_id == 7
        return [900, 901]

    monkeypatch.setattr(BookingService, "create_booking", create)
    monkeypatch.setattr(BookingService, "booking_notice_recipients", recipients)
    client = api_client()
    response = await client.post("/api/bookings", json={
        "service_id": 3, "staff_id": 9, "start": "2026-12-03T09:00:00+05:00",
    })
    await client.aclose()
    assert len(app.state.bot.messages) == 2
    assert response.status_code == 201
    assert response.json()["start"] == "2026-12-03T09:00:00+05:00"
    assert response.json()["status"] == "confirmed"


@pytest.mark.asyncio
async def test_booked_slot_returns_409(monkeypatch) -> None:
    async def conflict(_self, **_kwargs):
        raise BookingConflictError

    monkeypatch.setattr(BookingService, "create_booking", conflict)
    client = api_client()
    response = await client.post("/api/bookings", json={
        "service_id": 3, "staff_id": 9, "start": "2026-12-03T09:00:00+05:00",
    })
    await client.aclose()
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "slot_taken"


@pytest.mark.asyncio
async def test_booking_limit_returns_403(monkeypatch) -> None:
    async def limited(_self, **_kwargs):
        raise BookingLimitReachedError

    monkeypatch.setattr(BookingService, "create_booking", limited)
    client = api_client()
    response = await client.post("/api/bookings", json={
        "service_id": 3, "staff_id": 9, "start": "2026-12-03T09:00:00+05:00",
    })
    await client.aclose()
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "limit_reached"


@pytest.mark.asyncio
async def test_booking_requires_timezone_offset() -> None:
    client = api_client()
    response = await client.post("/api/bookings", json={
        "service_id": 3, "staff_id": 9, "start": "2026-12-03T09:00:00",
    })
    await client.aclose()
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.asyncio
async def test_customer_cannot_cancel_another_customers_booking(monkeypatch) -> None:
    async def not_owned(_self, business_id, customer_id, booking_id):
        assert (business_id, customer_id, booking_id) == (7, 17, 30)
        return None

    monkeypatch.setattr(BookingService, "customer_booking_detail", not_owned)
    client = api_client()
    response = await client.post("/api/bookings/30/cancel")
    await client.aclose()
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
