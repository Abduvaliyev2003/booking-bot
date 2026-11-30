import re
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.business import BusinessRepository
from app.repositories.customer import CustomerRepository
from app.utils.i18n import translate

START_COMMAND = re.compile(r"^/start(?:@\w+)?(?:\s+([\s\S]*))?$")


def _fallback_language(event: Any, saved_data: dict[str, Any]) -> str:
    language = saved_data.get("language")
    if language in {"uz", "ru"}:
        return language
    user = getattr(event, "from_user", None)
    return "ru" if user and (user.language_code or "").lower().startswith("ru") else "uz"


class BusinessMiddleware(BaseMiddleware):
    """Resolve the active tenant from /start payload or the user's Redis FSM data."""

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Any,
        data: dict[str, Any],
    ) -> Any:
        state = data.get("state")
        session: AsyncSession | None = data.get("session")
        saved = await state.get_data() if state else {}
        slug = saved.get("business_slug") or saved.get("slug")

        if isinstance(event, Message) and event.text:
            start_match = START_COMMAND.fullmatch(event.text.strip())
            if start_match:
                payload_slug = (start_match.group(1) or "").strip()
                await state.clear()
                if not payload_slug:
                    data["business"] = None
                    data["tenant"] = None
                    return await handler(event, data)
                slug = payload_slug
                await state.update_data(business_slug=slug)

        business = None
        if slug and session:
            business = await BusinessRepository(session).get_by_slug(str(slug))
            if business is not None and state:
                await state.update_data(business_slug=business.slug, business_id=business.id)
            elif state:
                await state.update_data(business_id=None)

        data["business"] = business
        data["tenant"] = business  # Keep the previous middleware injection name available.
        if business is not None and business.status != "active":
            language = _fallback_language(event, saved)
            customer = None
            user = data.get("event_from_user")
            if session and user:
                customer = await CustomerRepository(session).get_by_telegram_id(business.id, user.id)
            if customer and customer.language in {"uz", "ru"}:
                language = customer.language
            await event.answer(translate(language, "blocked_business"))
            return None
        return await handler(event, data)
