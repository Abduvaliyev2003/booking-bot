from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.repositories.reminder import ReminderDelivery
from app.services import reminders as reminder_module
from app.services.reminders import ReminderService


class NoWaitLimiter:
    async def acquire(self) -> None:
        return None


class FakeRepository:
    def __init__(self, delivery: ReminderDelivery) -> None:
        self.item = delivery
        self.session = SimpleNamespace(commit=AsyncMock())
        self.completed = False
        self.deactivated: list[tuple[int, int]] = []

    async def active_business_ids(self) -> list[int]:
        return [self.item.business.id]

    async def due_for_business(self, business_id: int, now: datetime, limit: int = 100):
        if business_id == self.item.business.id and not self.completed and self.item.reminder.send_at <= now:
            return [self.item.reminder]
        return []

    async def delivery(self, business_id: int, reminder_id: int):
        if business_id != self.item.business.id or reminder_id != self.item.reminder.id:
            return None
        return self.item

    async def mark_sent(self, business_id: int, reminder_id: int) -> None:
        if business_id == self.item.business.id and reminder_id == self.item.reminder.id:
            self.completed = True

    async def deactivate_customer(self, business_id: int, customer_id: int) -> None:
        self.deactivated.append((business_id, customer_id))


def make_delivery(*, status: str = "confirmed", start_delta: timedelta = timedelta(hours=2)) -> ReminderDelivery:
    now = datetime(2026, 11, 30, 9, tzinfo=timezone.utc)
    booking = SimpleNamespace(status=status, start_at=now + start_delta, id=42)
    reminder = SimpleNamespace(id=7, send_at=now - timedelta(minutes=1))
    business = SimpleNamespace(id=3, name="Test salon", phone="+998901112233", timezone="Asia/Tashkent", status="active")
    customer = SimpleNamespace(id=9, tg_id=1234, name="Ali", phone="+998901112244", language="uz", is_active=True)
    staff = SimpleNamespace(id=5, name="Usta")
    service = SimpleNamespace(id=2, name="Soch olish")
    return ReminderDelivery(reminder, booking, business, customer, staff, service)


@pytest.mark.asyncio
async def test_due_confirmed_reminder_is_sent_once() -> None:
    delivery = make_delivery()
    repository = FakeRepository(delivery)
    bot = SimpleNamespace(send_message=AsyncMock())
    service = ReminderService(repository, NoWaitLimiter())
    now = datetime(2026, 11, 30, 9, tzinfo=timezone.utc)

    assert await service.run_due(bot, now=now) == 1
    assert bot.send_message.await_count == 1
    assert "Test salon" in bot.send_message.await_args.args[1]
    assert "Soch olish" in bot.send_message.await_args.args[1]
    assert "Usta" in bot.send_message.await_args.args[1]
    assert "telefoni" in bot.send_message.await_args.args[1]
    assert await service.run_due(bot, now=now) == 0
    assert bot.send_message.await_count == 1


@pytest.mark.asyncio
async def test_cancelled_booking_is_skipped_and_marked_complete() -> None:
    delivery = make_delivery(status="cancelled")
    repository = FakeRepository(delivery)
    bot = SimpleNamespace(send_message=AsyncMock())
    service = ReminderService(repository, NoWaitLimiter())

    result = await service.run_due(bot, now=datetime(2026, 11, 30, 9, tzinfo=timezone.utc))

    assert result == 1
    bot.send_message.assert_not_awaited()
    assert repository.completed is True


@pytest.mark.asyncio
async def test_past_booking_is_skipped() -> None:
    delivery = make_delivery(start_delta=timedelta(minutes=-1))
    repository = FakeRepository(delivery)
    bot = SimpleNamespace(send_message=AsyncMock())
    service = ReminderService(repository, NoWaitLimiter())

    assert await service.run_due(bot, now=datetime(2026, 11, 30, 9, tzinfo=timezone.utc)) == 1
    bot.send_message.assert_not_awaited()
    assert repository.completed is True


@pytest.mark.asyncio
async def test_forbidden_customer_is_deactivated_and_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    class ForbiddenForTest(Exception):
        pass

    monkeypatch.setattr(reminder_module, "TelegramForbiddenError", ForbiddenForTest)
    delivery = make_delivery()
    repository = FakeRepository(delivery)
    bot = SimpleNamespace(send_message=AsyncMock(side_effect=ForbiddenForTest("blocked")))
    service = ReminderService(repository, NoWaitLimiter())

    assert await service.run_due(bot, now=datetime(2026, 11, 30, 9, tzinfo=timezone.utc)) == 1
    assert repository.deactivated == [(delivery.business.id, delivery.customer.id)]
    assert repository.completed is True
    bot.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_retry_after_waits_then_sends(monkeypatch: pytest.MonkeyPatch) -> None:
    class RetryAfterForTest(Exception):
        retry_after = 0

    monkeypatch.setattr(reminder_module, "TelegramRetryAfter", RetryAfterForTest)
    delivery = make_delivery()
    repository = FakeRepository(delivery)
    bot = SimpleNamespace(send_message=AsyncMock(side_effect=[RetryAfterForTest(), None]))
    service = ReminderService(repository, NoWaitLimiter())

    assert await service.run_due(bot, now=datetime(2026, 11, 30, 9, tzinfo=timezone.utc)) == 1
    assert bot.send_message.await_count == 2
    assert repository.completed is True
