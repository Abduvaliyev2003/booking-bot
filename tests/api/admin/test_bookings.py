import pytest

from app.api.deps import require_admin
from app.api.main import app
from app.services.booking import BookingService
from tests.api.helpers import api_client


@pytest.mark.asyncio
async def test_invalid_booking_status_transition_returns_422(monkeypatch) -> None:
    client = api_client()
    async def allow_admin() -> str:
        return "owner"
    async def invalid_transition(*_args, **_kwargs):
        return None
    app.dependency_overrides[require_admin] = allow_admin
    monkeypatch.setattr(BookingService, "transition_booking_status", invalid_transition)
    response = await client.post("/api/admin/bookings/50/status", json={"status": "done"})
    await client.aclose()
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
