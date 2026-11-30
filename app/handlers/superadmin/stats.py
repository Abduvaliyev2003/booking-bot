from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.filters.superadmin import IsSuperAdmin
from app.services.superadmin import SuperAdminService
from app.utils.i18n import Translator

router = Router(name="superadmin_stats")


@router.message(Command("sa_stats"), IsSuperAdmin())
async def stats(message: Message, session: AsyncSession, t: Translator) -> None:
    data = await SuperAdminService(session).stats()
    await message.answer(t("sa_stats_text", **data))
