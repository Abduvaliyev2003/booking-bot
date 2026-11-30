from typing import Protocol

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession


class PaymentProvider(Protocol):
    async def create_invoice(
        self, bot: Bot, *, chat_id: int, payload: str, title: str,
        description: str, amount: int, currency: str,
    ) -> None: ...

    async def handle_success(
        self, *, session: AsyncSession, payload: str, buyer_tg_id: int, currency: str,
        total_amount: int, provider_payment_id: str,
    ) -> bool: ...
