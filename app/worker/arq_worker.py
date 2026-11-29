import logging
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot
from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import select

from app.config import get_settings
from app.db.models import Reminder
from app.db.session import SessionFactory
from app.repositories.booking import BookingRepository

logger = logging.getLogger(__name__)
LOCALES = {lang: json.loads((Path(__file__).resolve().parents[1] / "locales" / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("uz", "ru")}


async def send_due_reminders(ctx) -> None:
    bot: Bot = ctx["bot"]
    async with SessionFactory() as session:
        repo = BookingRepository(session)
        for business_id in await repo.active_business_ids():
            business = await repo.business_by_id(business_id)
            if business is None:
                continue
            for reminder in await repo.due_reminders(business_id, datetime.now(timezone.utc)):
                details = await repo.booking_details(business_id, reminder.booking_id)
                if details is None:
                    reminder.sent = True
                    continue
                booking, customer, _, service = details
                if booking.status not in ("pending", "confirmed"):
                    reminder.sent = True
                    continue
                try:
                    local = booking.start_at.astimezone(ZoneInfo(business.timezone))
                    language = customer.language if customer.language in LOCALES else "uz"
                    message = LOCALES[language]["reminder"].format(service=service.name, when=local.strftime("%d.%m.%Y %H:%M"))
                    await bot.send_message(customer.tg_id, message)
                    reminder.sent = True
                except Exception:
                    logger.exception("Unable to deliver booking reminder", extra={"business_id": business_id, "reminder_id": reminder.id, "booking_id": booking.id})
        await session.commit()


async def startup(ctx) -> None:
    settings = get_settings()
    ctx["bot"] = Bot(settings.bot_token.get_secret_value())


async def shutdown(ctx) -> None:
    await ctx["bot"].session.close()


class WorkerSettings:
    functions = [send_due_reminders]
    cron_jobs = [cron(send_due_reminders, minute=set(range(60)), second=0)]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
