from datetime import date, timedelta

import pytest

from app.api.deps import require_admin
from app.api.main import app
from tests.api.helpers import api_client


@pytest.mark.asyncio
async def test_stats_reject_date_ranges_longer_than_366_days() -> None:
    client = api_client()
    async def allow_admin() -> str:
        return "owner"
    app.dependency_overrides[require_admin] = allow_admin
    start = date(2026, 1, 1)
    end = start + timedelta(days=366)
    response = await client.get("/api/admin/stats", params={"date_from": start.isoformat(), "date_to": end.isoformat()})
    await client.aclose()
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
