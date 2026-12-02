import pytest

from app.api.deps import require_admin
from app.api.main import app
from app.services.catalog import CatalogService, StaffLimitReachedError
from tests.api.helpers import api_client


@pytest.mark.asyncio
async def test_staff_plan_limit_returns_403(monkeypatch) -> None:
    client = api_client()
    async def allow_admin() -> str:
        return "owner"
    async def over_limit(*_args, **_kwargs):
        raise StaffLimitReachedError
    app.dependency_overrides[require_admin] = allow_admin
    monkeypatch.setattr(CatalogService, "add_staff", over_limit)
    response = await client.post("/api/admin/staff", json={"name": "New specialist", "service_ids": []})
    await client.aclose()
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "limit_reached"
