import pytest

from tests.api.helpers import api_client


@pytest.mark.asyncio
async def test_customer_is_forbidden_from_business_admin_api() -> None:
    client = api_client()
    response = await client.get("/api/admin/services", headers={"X-Business-Slug": "clinic"})
    await client.aclose()
    assert response.status_code == 403
    assert response.json() == {"error": {"code": "forbidden", "message": "Business administrator access is required"}}


@pytest.mark.asyncio
async def test_tenant_admin_gate_is_applied_to_all_admin_routes() -> None:
    client = api_client()
    response = await client.get("/api/admin/billing", headers={"X-Business-Slug": "clinic"})
    await client.aclose()
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
