from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from httpx import ASGITransport, AsyncClient

from app.api.auth import TelegramWebAppUser
from app.api.deps import enforce_rate_limit, get_business, get_customer, get_session, get_user
from app.api.main import app


class FakeSession:
    async def commit(self):
        return None

    async def rollback(self):
        return None

    async def scalar(self, _statement):
        return None


class FakeBot:
    def __init__(self):
        self.messages = []

    async def send_message(self, chat_id, text):
        self.messages.append((chat_id, text))


def api_client(*, business=None, customer=None, session=None) -> AsyncClient:
    async def fake_user():
        return TelegramWebAppUser(id=42, first_name="Mini", language_code="uz")

    async def fake_business():
        return business or SimpleNamespace(
            id=7, name="Clinic", phone="+998901234567", address="Center", timezone="Asia/Tashkent",
            language_default="uz", owner_tg_id=900, slug="clinic", status="active",
        )

    async def fake_customer():
        return customer or SimpleNamespace(
            id=17, business_id=7, tg_id=42, name="Mini User", phone="+998901234567", language="uz",
        )

    async def fake_session():
        return session or FakeSession()

    async def no_rate_limit():
        return None

    app.dependency_overrides.clear()
    app.dependency_overrides[get_user] = fake_user
    app.dependency_overrides[get_business] = fake_business
    app.dependency_overrides[get_customer] = fake_customer
    app.dependency_overrides[get_session] = fake_session
    app.dependency_overrides[enforce_rate_limit] = no_rate_limit
    app.state.bot = FakeBot()
    app.state.redis = SimpleNamespace()
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def model_rows():
    start = datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc)
    booking = SimpleNamespace(
        id=30, business_id=7, customer_id=17, start_at=start,
        end_at=datetime(2026, 12, 3, 4, 30, tzinfo=timezone.utc),
        price=Decimal("25000.00"), status="confirmed",
    )
    service = SimpleNamespace(id=3, business_id=7, name="Checkup", price=Decimal("25000.00"), duration_min=30)
    staff = SimpleNamespace(id=9, business_id=7, name="Doctor")
    return booking, service, staff
