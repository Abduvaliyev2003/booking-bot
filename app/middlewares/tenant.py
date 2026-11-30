from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.booking import BookingService


class TenantMiddleware(BaseMiddleware):
    async def __call__(self, handler: Callable[[Any, dict[str, Any]], Awaitable[Any]], event: Any, data: dict[str, Any]) -> Any:
        state = data.get("state")
        session: AsyncSession | None = data.get("session")
        tenant = data.get("business")
        if state and session:
            saved = await state.get_data()
            business_id = saved.get("business_id")
            if business_id:
                tenant = await BookingService(session).business_by_id(int(business_id))
        data["tenant"] = tenant
        return await handler(event, data)
