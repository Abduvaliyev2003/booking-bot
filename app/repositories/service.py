from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Service


class ServiceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_business(self, business_id: int, *, include_inactive: bool = False) -> list[Service]:
        query = select(Service).where(Service.business_id == business_id)
        if not include_inactive:
            query = query.where(Service.is_active.is_(True))
        return list((await self.session.scalars(query.order_by(Service.id))).all())

    async def get(self, business_id: int, service_id: int, *, active_only: bool = False) -> Service | None:
        conditions = [Service.business_id == business_id, Service.id == service_id]
        if active_only:
            conditions.append(Service.is_active.is_(True))
        return await self.session.scalar(select(Service).where(*conditions))

    async def create(self, business_id: int, name: str, price: Decimal, duration_min: int) -> Service:
        service = Service(business_id=business_id, name=name, price=price, duration_min=duration_min, is_active=True)
        self.session.add(service)
        await self.session.flush()
        return service

    async def update(
        self, business_id: int, service_id: int, *, name: str | None = None,
        price: Decimal | None = None, duration_min: int | None = None, include_inactive: bool = False,
    ) -> Service | None:
        service = await self.get(business_id, service_id, active_only=not include_inactive)
        if service is None:
            return None
        if name is not None:
            service.name = name
        if price is not None:
            service.price = price
        if duration_min is not None:
            service.duration_min = duration_min
        await self.session.flush()
        return service

    async def deactivate(self, business_id: int, service_id: int) -> bool:
        service = await self.get(business_id, service_id, active_only=True)
        if service is None:
            return False
        service.is_active = False
        await self.session.flush()
        return True
