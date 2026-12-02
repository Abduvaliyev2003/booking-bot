from types import SimpleNamespace
import pytest

from app.api.deps import get_business
from app.api.main import app
from tests.api.helpers import FakeSession, api_client


@pytest.mark.asyncio
async def test_blocked_business_is_forbidden() -> None:
    client = api_client()
    app.dependency_overrides.pop(get_business, None)

    class Session(FakeSession):
        async def scalar(self, _statement):
            return SimpleNamespace(
                id=7, name="Clinic", phone="+998901234567", address=None,
                timezone="Asia/Tashkent", language_default="uz", slug="clinic", status="blocked",
            )

    from app.api.deps import get_session
    async def fake_session():
        return Session()
    app.dependency_overrides[get_session] = fake_session
    response = await client.get("/api/business", headers={"X-Business-Slug": "clinic"})
    await client.aclose()
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "business_blocked"


@pytest.mark.asyncio
async def test_unknown_business_slug_is_not_found() -> None:
    client = api_client()
    app.dependency_overrides.pop(get_business, None)

    class Session(FakeSession):
        async def scalar(self, _statement):
            return None

    from app.api.deps import get_session
    async def fake_session():
        return Session()
    app.dependency_overrides[get_session] = fake_session
    response = await client.get("/api/business", headers={"X-Business-Slug": "missing"})
    await client.aclose()
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
