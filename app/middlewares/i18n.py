from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.customer import CustomerRepository
from app.utils.i18n import load_catalogs, translator


class LocaleMiddleware(BaseMiddleware):
    def __init__(self) -> None:
        self.messages = load_catalogs()

    async def __call__(self, handler: Callable[[Any, dict[str, Any]], Awaitable[Any]], event: Any, data: dict[str, Any]) -> Any:
        user = data.get("event_from_user")
        lang = "uz"
        if user is not None:
            state = data.get("state")
            if state:
                saved = await state.get_data()
                lang = saved.get("language", "uz")
            business = data.get("business")
            session: AsyncSession | None = data.get("session")
            if business is not None and session is not None:
                customer = await CustomerRepository(session).get_by_telegram_id(business.id, user.id)
                if customer is not None and customer.language in self.messages:
                    lang = customer.language
            if lang not in self.messages:
                lang = "ru" if (user.language_code or "").lower().startswith("ru") else "uz"
        data["lang"] = lang
        data["tr"] = self.messages[lang]
        data["t"] = translator(lang)
        return await handler(event, data)
