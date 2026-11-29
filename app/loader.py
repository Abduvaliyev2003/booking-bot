from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis

from app.config import Settings
from app.handlers import build_router
from app.middlewares.i18n import LocaleMiddleware
from app.middlewares.session import DbSessionMiddleware
from app.middlewares.tenant import TenantMiddleware
from app.middlewares.throttling import ThrottlingMiddleware


def create_dispatcher(settings: Settings) -> tuple[Bot, Dispatcher, Redis]:
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    storage = RedisStorage(redis=redis)
    bot = Bot(token=settings.bot_token.get_secret_value())
    dispatcher = Dispatcher(storage=storage)
    dispatcher.include_router(build_router())
    dispatcher.update.outer_middleware(DbSessionMiddleware())
    locale = LocaleMiddleware()
    dispatcher.message.outer_middleware(locale)
    dispatcher.callback_query.outer_middleware(locale)
    tenant = TenantMiddleware()
    dispatcher.message.outer_middleware(tenant)
    dispatcher.callback_query.outer_middleware(tenant)
    throttle = ThrottlingMiddleware(redis)
    dispatcher.message.outer_middleware(throttle)
    dispatcher.callback_query.outer_middleware(throttle)
    return bot, dispatcher, redis
