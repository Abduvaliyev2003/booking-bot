from typing import Any

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.repositories.business_user import BusinessUserRepository
from app.utils.i18n import Translator


class IsBusinessAdmin(BaseFilter):
    async def __call__(
        self,
        event: Message | CallbackQuery,
        business: Business | None,
        session: AsyncSession,
        t: Translator,
    ) -> bool | dict[str, Any]:
        if business is None:
            await self._answer(event, t("admin_no_business"))
            return False
        role = await BusinessUserRepository(session).role_for(business.id, event.from_user.id)
        if role not in {"owner", "admin"}:
            await self._answer(event, t("admin_forbidden"))
            return False
        return {"business_role": role}

    @staticmethod
    async def _answer(event: Message | CallbackQuery, text: str) -> None:
        if isinstance(event, CallbackQuery):
            await event.answer(text, show_alert=True)
        else:
            await event.answer(text)


class LocalizedText(BaseFilter):
    def __init__(self, key: str) -> None:
        self.key = key

    async def __call__(self, message: Message, t: Translator) -> bool:
        return message.text == t(self.key)
