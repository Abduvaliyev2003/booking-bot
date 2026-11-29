from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from redis.asyncio import Redis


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
                    await answer(data.get("tr", {}).get("slow_down", ""))
                return None
        return await handler(event, data)
