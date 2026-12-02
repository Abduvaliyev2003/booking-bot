import pytest

from app.api.deps import require_admin
from app.api.main import app
from tests.api.helpers import api_client


@pytest.mark.asyncio
async def test_overlapping_schedule_ranges_are_rejected() -> None:
    client = api_client()
    async def allow_admin() -> str:
        return "owner"
    app.dependency_overrides[require_admin] = allow_admin
    response = await client.put("/api/admin/staff/9/schedule", json={"hours": [
        {"weekday": 1, "start_time": "09:00", "end_time": "12:00"},
        {"weekday": 1, "start_time": "11:00", "end_time": "13:00"},
    ]})
    await client.aclose()
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
