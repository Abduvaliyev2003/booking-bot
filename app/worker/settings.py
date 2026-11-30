import logging

from aiogram import Bot
from arq import cron
from arq.connections import RedisSettings

from app.config import get_settings
from app.db.session import engine
from app.services.reminders import SendRateLimiter
from app.utils.logger import configure_logging
from app.utils.sentry import configure_sentry
from app.worker.tasks import dispatch_pending_broadcasts, process_subscription_lifecycle, send_broadcast, send_due_reminders, send_due_reviews

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, object]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_sentry(settings)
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
    functions = [send_due_reminders, send_due_reviews, send_broadcast, dispatch_pending_broadcasts, process_subscription_lifecycle]
    cron_jobs = [
        cron(send_due_reminders, minute=set(range(60)), second=0),
        cron(send_due_reviews, minute=set(range(60)), second=15),
        cron(dispatch_pending_broadcasts, minute=set(range(60)), second=30),
        cron(process_subscription_lifecycle, weekday=set(range(7)), hour=0, minute=10, second=0),
    ]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 4
