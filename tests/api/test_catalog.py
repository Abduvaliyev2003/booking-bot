from types import SimpleNamespace

from fastapi import status
import pytest

from app.services.booking import BookingService
from tests.api.helpers import api_client


@pytest.mark.asyncio
async def test_services_are_listed_for_current_business(monkeypatch) -> None:
    async def list_services(_self, business_id):
        assert business_id == 7
        return [SimpleNamespace(id=3, name="Checkup", price=25000, duration_min=30)]

    monkeypatch.setattr(BookingService, "list_services", list_services)
    client = api_client()
    response = await client.get("/api/services")
    await client.aclose()
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == [{"id": 3, "name": "Checkup", "price": "25000", "duration_min": 30}]


@pytest.mark.asyncio
async def test_staff_service_id_from_another_business_is_not_found(monkeypatch) -> None:
    async def missing_service(_self, business_id, service_id):
        assert business_id == 7
        assert service_id == 999
        return None

    monkeypatch.setattr(BookingService, "service", missing_service)
    client = api_client()
    response = await client.get("/api/staff?service_id=999")
    await client.aclose()
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["error"]["code"] == "not_found"
