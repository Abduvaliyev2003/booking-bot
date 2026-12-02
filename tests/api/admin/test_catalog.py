import pytest

from app.api.deps import require_admin
from app.api.main import app
from app.services.catalog import CatalogService
from tests.api.helpers import api_client


@pytest.mark.asyncio
async def test_service_id_outside_tenant_returns_404(monkeypatch) -> None:
    client = api_client()
    async def allow_admin() -> str:
        return "admin"
    async def missing_service(*_args, **_kwargs):
        return None
    app.dependency_overrides[require_admin] = allow_admin
    monkeypatch.setattr(CatalogService, "update_service", missing_service)
    response = await client.patch("/api/admin/services/999", json={"name": "Changed"})
    await client.aclose()
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
