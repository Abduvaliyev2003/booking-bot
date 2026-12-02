from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Customer
from app.utils.phone import normalize_uzbek_phone


class CustomerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_telegram_id(self, business_id: int, tg_id: int) -> Customer | None:
        return await self.session.scalar(select(Customer).where(
            Customer.business_id == business_id,
            Customer.tg_id == tg_id,
        ))

    async def create_mini_app_customer(self, *, business_id: int, tg_id: int, name: str, language: str) -> Customer:
        statement = insert(Customer).values(
            business_id=business_id, tg_id=tg_id, name=name[:200], phone="",
            language=language if language in {"uz", "ru"} else "uz", is_active=True,
        ).on_conflict_do_nothing(index_elements=[Customer.business_id, Customer.tg_id]).returning(Customer)
        customer = await self.session.scalar(statement)
        if customer is not None:
            return customer
        existing = await self.get_by_telegram_id(business_id, tg_id)
        if existing is None:
            raise RuntimeError("Mini App customer upsert returned no row")
        return existing

    async def update_profile(self, business_id: int, tg_id: int, *, phone: str | None = None, language: str | None = None) -> Customer | None:
        customer = await self.get_by_telegram_id(business_id, tg_id)
        if customer is None:
            return None
        if phone is not None:
            customer.phone = normalize_uzbek_phone(phone)
        if language is not None:
            if language not in {"uz", "ru"}:
                raise ValueError("invalid_language")
            customer.language = language
        await self.session.flush()
        return customer

    async def save_contact(
        self,
        *,
        business_id: int,
        tg_id: int,
        name: str,
        phone: str,
        language: str,
    ) -> Customer:
        phone = normalize_uzbek_phone(phone)
        statement = insert(Customer).values(
            business_id=business_id,
            tg_id=tg_id,
            name=name[:200],
            phone=phone[:32],
            language=language,
            is_active=True,
        ).on_conflict_do_update(
            index_elements=[Customer.business_id, Customer.tg_id],
            set_={"name": name[:200], "phone": phone[:32], "language": language, "is_active": True},
        ).returning(Customer)
        customer = await self.session.scalar(statement)
        if customer is None:
            raise RuntimeError("Customer upsert returned no row")
        return customer

    async def anonymize(self, business_id: int, tg_id: int) -> bool:
        result = await self.session.execute(
            update(Customer).where(Customer.business_id == business_id, Customer.tg_id == tg_id)
            .values(name="O'chirilgan foydalanuvchi", phone="", is_active=False)
        )
        return bool(result.rowcount)
