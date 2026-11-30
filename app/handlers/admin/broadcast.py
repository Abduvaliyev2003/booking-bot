import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from arq import create_pool
from arq.connections import RedisSettings
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Business
from app.filters.roles import IsBusinessAdmin, LocalizedText
from app.services.broadcasts import BroadcastLimitError, BroadcastService
from app.keyboards.billing import upgrade_keyboard
from app.states.broadcast import BroadcastFlow
from app.utils.i18n import Translator

router = Router(name="admin_broadcast")
logger = logging.getLogger(__name__)


class BroadcastCallback(CallbackData, prefix="brd"):
    action: str


def _confirmation_keyboard(t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=t("broadcast_send"), callback_data=BroadcastCallback(action="send").pack())
    builder.button(text=t("admin_cancel"), callback_data=BroadcastCallback(action="cancel").pack())
    builder.adjust(2)
    return builder.as_markup()


@router.message(Command("broadcast"), IsBusinessAdmin())
@router.message(LocalizedText("admin_broadcast"), IsBusinessAdmin())
async def begin(message: Message, state: FSMContext, t: Translator) -> None:
    await state.set_state(BroadcastFlow.content)
    await message.answer(t("broadcast_prompt"))


@router.message(Command("cancel"), BroadcastFlow.content)
@router.message(Command("cancel"), BroadcastFlow.preview)
async def cancel_flow(message: Message, state: FSMContext, t: Translator) -> None:
    await state.clear()
    await message.answer(t("broadcast_cancelled"))


@router.message(BroadcastFlow.content, F.text | F.photo)
async def preview(message: Message, state: FSMContext, t: Translator) -> None:
    text = (message.text or message.caption or "").strip()
    if len(text) > 3000:
        await message.answer(t("broadcast_too_long"))
        return
    photo_id = message.photo[-1].file_id if message.photo else None
    if not text and not photo_id:
        await message.answer(t("broadcast_empty"))
        return
    await state.update_data(broadcast_text=text, broadcast_photo=photo_id)
    await state.set_state(BroadcastFlow.preview)
    if photo_id:
        if len(text) <= 1024:
            await message.answer_photo(photo_id, caption=text or None, reply_markup=_confirmation_keyboard(t))
        else:
            await message.answer_photo(photo_id)
            await message.answer(text, reply_markup=_confirmation_keyboard(t))
    else:
        await message.answer(text, reply_markup=_confirmation_keyboard(t))


@router.message(BroadcastFlow.content)
async def unsupported_content(message: Message, t: Translator) -> None:
    await message.answer(t("broadcast_empty"))


@router.callback_query(BroadcastCallback.filter(), IsBusinessAdmin())
async def confirm(callback: CallbackQuery, callback_data: BroadcastCallback, business: Business, state: FSMContext, session: AsyncSession, bot: Bot, t: Translator, lang: str) -> None:
    if await state.get_state() != BroadcastFlow.preview.state:
        await callback.answer(t("broadcast_stale"), show_alert=True)
        return
    if callback_data.action == "cancel":
        await state.clear()
        await callback.message.answer(t("broadcast_cancelled"))
        await callback.answer()
        return
    if callback_data.action != "send":
        await callback.answer(t("broadcast_empty"), show_alert=True)
        return
    data = await state.get_data()
    try:
        service = BroadcastService(session)
        broadcast_id = await service.create(business.id, data.get("broadcast_text", ""), data.get("broadcast_photo"), business.timezone, lang)
        await service.repo.enqueue_recipients(business.id, broadcast_id)
        await session.commit()
        pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
        try:
            await pool.enqueue_job("send_broadcast", business.id, broadcast_id, _job_id=f"broadcast:{business.id}:{broadcast_id}")
        finally:
            await pool.aclose()
    except BroadcastLimitError:
        await callback.message.answer(t("broadcast_limit_upgrade"), reply_markup=upgrade_keyboard(t))
        try:
            await bot.send_message(business.owner_tg_id, t("broadcast_limit_upgrade"), reply_markup=upgrade_keyboard(t))
        except Exception:
            logger.exception("Failed to notify owner about broadcast limit", extra={"business_id": business.id})
        await callback.answer()
        return
    except Exception:
        logger.exception("Could not queue business broadcast", extra={"business_id": business.id})
        await callback.answer(t("error"), show_alert=True)
        return
    await state.clear()
    await callback.message.answer(t("broadcast_queued"))
    await callback.answer()


