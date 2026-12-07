from aiogram import F, Router

from app.handlers.admin import router as admin_router
from app.handlers.start import router as start_router
from app.handlers.help import router as help_router
from app.handlers.customer import router as customer_router
from app.handlers.superadmin import router as superadmin_router


def build_router() -> Router:
    router = Router()
    # Booking details, phone numbers and owner reports must never be handled in groups.
    router.message.filter(F.chat.type == "private")
    router.callback_query.filter(F.message.chat.type == "private")
    router.include_router(start_router)
    router.include_router(help_router)
    router.include_router(customer_router)
    router.include_router(admin_router)
    router.include_router(superadmin_router)
    from aiogram.filters import StateFilter
    from aiogram.types import Message
    from app.utils.i18n import Translator

    @router.message(StateFilter(None), F.text)
    async def unknown_text(message: Message, t: Translator) -> None:
        await message.answer(t("unknown_message"))
    return router
