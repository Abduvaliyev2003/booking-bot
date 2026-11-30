from aiogram.filters import BaseFilter
from aiogram.types import Message

from app.config import get_settings


class IsSuperAdmin(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        return message.from_user is not None and message.from_user.id in get_settings().superadmin_ids
