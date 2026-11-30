from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.filters import superadmin as superadmin_filter
from app.services.broadcasts import BroadcastLimitError, check_broadcast_limits
from app.services.reviews import ReviewService
from app.utils.phone import normalize_uzbek_phone


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+998 90 123 45 67", "+998901234567"),
        ("90-123-45-67", "+998901234567"),
        ("998901234567", "+998901234567"),
        ("0 90 123 45 67", "+998901234567"),
    ],
)
def test_phone_normalization(raw: str, expected: str) -> None:
    assert normalize_uzbek_phone(raw) == expected


@pytest.mark.parametrize("raw", ["123", "+1 202 555 0100", "99890123456", "abc"])
def test_invalid_phone_is_rejected(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_uzbek_phone(raw)


def test_broadcast_limits_for_free_and_daily_cap() -> None:
    check_broadcast_limits(plan_name="Free", monthly_count=0, daily_count=1)
    with pytest.raises(BroadcastLimitError):
        check_broadcast_limits(plan_name="Free", monthly_count=1, daily_count=0)
    with pytest.raises(BroadcastLimitError):
        check_broadcast_limits(plan_name="Pro", monthly_count=20, daily_count=2)
    check_broadcast_limits(plan_name="Pro", monthly_count=20, daily_count=1)


@pytest.mark.asyncio
async def test_superadmin_filter_allows_only_configured_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(superadmin_filter, "get_settings", lambda: SimpleNamespace(superadmin_ids=[10, 20]))
    guard = superadmin_filter.IsSuperAdmin()
    assert await guard(SimpleNamespace(from_user=SimpleNamespace(id=20))) is True
    assert await guard(SimpleNamespace(from_user=SimpleNamespace(id=30))) is False


@pytest.mark.asyncio
async def test_review_request_sends_once_and_marks_request() -> None:
    class FakeReviewRepository:
        def __init__(self) -> None:
            self.session = SimpleNamespace(commit=self.commit)
            self.marked: list[tuple[int, int, datetime]] = []
            self.sent = False

        async def due_requests(self, now: datetime, limit: int):
            if self.sent:
                return []
            return [(
                SimpleNamespace(id=7, business_id=2, start_at=now - timedelta(hours=3)),
                SimpleNamespace(id=2, name="Salon", timezone="Asia/Tashkent"),
                SimpleNamespace(id=5, tg_id=99, language="uz", is_active=True),
                SimpleNamespace(name="Soch olish"),
                SimpleNamespace(name="Ali"),
            )]

        async def mark_requested(self, business_id: int, booking_id: int, at: datetime) -> None:
            self.marked.append((business_id, booking_id, at))
            self.sent = True

        async def commit(self) -> None:
            return None

    class FakeBot:
        def __init__(self) -> None:
            self.messages: list[tuple[int, str, object]] = []

        async def send_message(self, chat_id: int, text: str, reply_markup=None) -> None:
            self.messages.append((chat_id, text, reply_markup))

    repo, bot = FakeReviewRepository(), FakeBot()
    service = ReviewService(repo)
    now = datetime.now(timezone.utc)
    assert await service.send_due_requests(bot, now=now) == 1
    assert await service.send_due_requests(bot, now=now) == 0
    assert len(bot.messages) == 1
    assert repo.marked[0][:2] == (2, 7)


@pytest.mark.asyncio
async def test_review_submission_is_customer_scoped_and_unique() -> None:
    class FakeReviewRepository:
        def __init__(self) -> None:
            self.saved_comment: str | None = None
            self.duplicate = False

        async def booking_for_customer(self, business_id: int, booking_id: int, tg_id: int):
            if (business_id, booking_id, tg_id) != (2, 7, 99):
                return None
            return (SimpleNamespace(id=7), SimpleNamespace(id=2), SimpleNamespace(id=5), SimpleNamespace(name="Service"))

        async def save(self, *, business_id: int, booking_id: int, customer_id: int, rating: int, comment: str | None):
            if self.duplicate:
                return None
            self.saved_comment = comment
            return SimpleNamespace(rating=rating, comment=comment)

    repo = FakeReviewRepository()
    service = ReviewService(repo)
    review, *_ = await service.create(business_id=2, booking_id=7, tg_id=99, rating=2, comment="Izoh")
    assert review.rating == 2
    assert repo.saved_comment == "Izoh"
    repo.duplicate = True
    with pytest.raises(ValueError, match="review_already_exists"):
        await service.create(business_id=2, booking_id=7, tg_id=99, rating=2)
    with pytest.raises(ValueError, match="review_not_allowed"):
        await service.create(business_id=2, booking_id=7, tg_id=100, rating=5)
