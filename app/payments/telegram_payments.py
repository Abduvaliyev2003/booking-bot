from aiogram import Bot
from aiogram.types import LabeledPrice
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.billing import BillingService


class TelegramPaymentsProvider:
    async def create_invoice(
        self, bot: Bot, *, chat_id: int, payload: str, title: str,
        description: str, amount: int, currency: str,
    ) -> None:
        await bot.send_invoice(
            chat_id=chat_id,
            title=title[:32],
            description=description[:255],
            payload=payload,
            provider_token="",
            currency=currency,
            prices=[LabeledPrice(label=title[:32], amount=amount)],
        )

    async def handle_success(
        self, *, session: AsyncSession, payload: str, buyer_tg_id: int,
        currency: str, total_amount: int, provider_payment_id: str,
    ) -> bool:
        return await BillingService(session).handle_telegram_success(
            payload, buyer_tg_id, currency, total_amount, provider_payment_id,
        )
