from datetime import datetime, timezone

from sqlalchemy import and_, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Business, Customer
from app.utils.phone import normalize_uzbek_phone


class CustomerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_telegram_id(self, business_id: int, tg_id: int) -> Customer | None:
        return await self.session.scalar(select(Customer).where(
            Customer.business_id == business_id,
            Customer.tg_id == tg_id,
        ))

    async def businesses_for_telegram_user(self, tg_id: int, *, limit: int = 5) -> list[tuple[Business, Customer, datetime | None]]:
        """Return active customer tenants, with each customer's latest past visit."""
        latest_visit = func.max(Booking.start_at).label("last_visit")
        query = select(Business, Customer, latest_visit).join(
            Customer, Customer.business_id == Business.id,
        ).outerjoin(
            Booking,
            and_(
                Booking.business_id == Customer.business_id,
                Booking.customer_id == Customer.id,
                Booking.start_at < datetime.now(timezone.utc),
                Booking.status.in_(("done", "confirmed")),
            ),
        ).where(
            Customer.tg_id == tg_id,
            Customer.is_active.is_(True),
            Business.status == "active",
        ).group_by(Business.id, Customer.id).order_by(
            latest_visit.desc().nullslast(), Customer.created_at.desc(), Business.id,
        ).limit(max(1, limit))
        return [(business, customer, last_visit) for business, customer, last_visit in (await self.session.execute(query)).all()]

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
