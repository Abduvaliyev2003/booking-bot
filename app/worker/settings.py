import logging

from aiogram import Bot
from arq import cron
from arq.connections import RedisSettings

from app.config import get_settings
from app.db.session import engine
from app.services.reminders import SendRateLimiter
from app.utils.logger import configure_logging
from app.worker.tasks import send_due_reminders

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, object]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    ctx["bot"] = Bot(settings.bot_token.get_secret_value())
    ctx["rate_limiter"] = SendRateLimiter(messages_per_second=25)
    logger.info("Reminder worker started")


async def shutdown(ctx: dict[str, object]) -> None:
    bot = ctx.get("bot")
    if isinstance(bot, Bot):
        await bot.session.close()
    await engine.dispose()
    logger.info("Reminder worker stopped")


class WorkerSettings:
    functions = [send_due_reminders]
    cron_jobs = [cron(send_due_reminders, minute=set(range(60)), second=0)]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 4
