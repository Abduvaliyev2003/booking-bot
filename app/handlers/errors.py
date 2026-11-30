import logging
from typing import Any

from aiogram.types.error_event import ErrorEvent

from app.utils.i18n import translate

logger = logging.getLogger(__name__)


async def handle_error(event: ErrorEvent, exception: Exception, **context: Any) -> bool:
    logger.error(
        "Unhandled bot update error",
        exc_info=(type(exception), exception, exception.__traceback__),
        extra={"update_id": event.update.update_id},
    )
    update = event.update
    language = context.get("lang", "uz")
    response = translate(language, "error")
    if update.callback_query is not None:
        try:
            await update.callback_query.answer(response, show_alert=True)
        except Exception:
            logger.exception("Failed to send error response to user", extra={"update_id": update.update_id})
    elif update.message is not None:
        try:
            await update.message.answer(response)
        except Exception:
            logger.exception("Failed to send error response to user", extra={"update_id": update.update_id})
    return True
