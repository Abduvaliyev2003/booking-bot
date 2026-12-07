from sqlalchemy.ext.asyncio import AsyncSession

from datetime import datetime

from app.db.models import Business, Customer
from app.repositories.business import BusinessRepository
from app.repositories.customer import CustomerRepository


class StartService:
    def __init__(self, session: AsyncSession) -> None:
        self.businesses = BusinessRepository(session)
        self.customers = CustomerRepository(session)

    async def business_by_slug(self, slug: str) -> Business | None:
        return await self.businesses.get_by_slug(slug)

    async def customer(self, business_id: int, tg_id: int) -> Customer | None:
        return await self.customers.get_by_telegram_id(business_id, tg_id)

    async def businesses_for_customer(self, tg_id: int, limit: int = 5) -> list[tuple[Business, Customer, datetime | None]]:
        return await self.customers.businesses_for_telegram_user(tg_id, limit=limit)

    async def ensure_mini_app_customer(
        self, *, business_id: int, tg_id: int, name: str, language: str,
    ) -> Customer:
        customer = await self.customers.get_by_telegram_id(business_id, tg_id)
        if customer is not None:
            return customer
        return await self.customers.create_mini_app_customer(
            business_id=business_id, tg_id=tg_id, name=name, language=language,
        )

    async def update_customer_profile(
        self, business_id: int, tg_id: int, *, phone: str | None = None, language: str | None = None,
    ) -> Customer | None:
        return await self.customers.update_profile(business_id, tg_id, phone=phone, language=language)

    async def save_customer_contact(
        self, *, business_id: int, tg_id: int, name: str, phone: str, language: str,
    ) -> Customer:
        return await self.customers.save_contact(
            business_id=business_id, tg_id=tg_id, name=name, phone=phone, language=language,
        )
