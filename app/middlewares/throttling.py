from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from redis.asyncio import Redis

from app.utils.i18n import translate


class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self, redis: Redis, interval_seconds: int = 1) -> None:
        self.redis, self.interval_seconds = redis, interval_seconds

    async def __call__(self, handler: Callable[[Any, dict[str, Any]], Awaitable[Any]], event: Any, data: dict[str, Any]) -> Any:
        user = data.get("event_from_user")
        if user is not None:
            key = f"throttle:{user.id}"
            allowed = await self.redis.set(key, "1", ex=self.interval_seconds, nx=True)
            if not allowed:
                answer = getattr(event, "answer", None)
                if answer:
                    translate_func = data.get("t")
                    if translate_func is not None:
                        text = translate_func("slow_down")
                    else:
                        state = data.get("state")
                        saved = await state.get_data() if state else {}
                        user_language = getattr(user, "language_code", "") or ""
                        language = saved.get("language") or ("ru" if user_language.lower().startswith("ru") else "uz")
                        text = translate(language, "slow_down")
                    await answer(text)
                return None
        return await handler(event, data)
