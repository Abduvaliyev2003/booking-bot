import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.filters.superadmin import IsSuperAdmin
from app.repositories.superadmin import SuperAdminRepository
from app.utils.i18n import Translator

router = Router(name="superadmin_businesses")
logger = logging.getLogger(__name__)


class SuperBusinessCallback(CallbackData, prefix="sab"):
    action: str
    business_id: int
    value: int = 0
    page: int = 0


async def render(message: Message, session: AsyncSession, t: Translator, page: int = 0) -> None:
    repo = SuperAdminRepository(session)
    rows, total = await repo.businesses(offset=page * 8, limit=8)
    if not rows:
        await message.answer(t("sa_businesses_empty"))
        return
    builder = InlineKeyboardBuilder()
    lines: list[str] = []
    for business, plan, count in rows:
        lines.append(t("sa_business_row", id=business.id, name=business.name, owner=business.owner_tg_id, plan=plan.name if plan else "—", bookings=count, status=business.status))
        action = "block" if business.status == "active" else "unblock"
        builder.button(text=t(f"sa_{action}"), callback_data=SuperBusinessCallback(action=action, business_id=business.id, page=page).pack())
        builder.button(text=t("sa_change_plan"), callback_data=SuperBusinessCallback(action="plans", business_id=business.id, page=page).pack())
    if page:
        builder.button(text=t("admin_previous"), callback_data=SuperBusinessCallback(action="page", business_id=0, page=page - 1).pack())
    if (page + 1) * 8 < total:
        builder.button(text=t("admin_next"), callback_data=SuperBusinessCallback(action="page", business_id=0, page=page + 1).pack())
    builder.adjust(2)
    await message.answer("\n\n".join(lines), reply_markup=builder.as_markup())


@router.message(Command("sa_businesses"), IsSuperAdmin())
async def list_businesses(message: Message, session: AsyncSession, t: Translator) -> None:
    await render(message, session, t)


@router.callback_query(SuperBusinessCallback.filter(), IsSuperAdmin())
async def business_action(callback: CallbackQuery, callback_data: SuperBusinessCallback, session: AsyncSession, bot: Bot, t: Translator) -> None:
    repo = SuperAdminRepository(session)
    answer_key: str | None = None
    if callback_data.action == "page":
        await render(callback.message, session, t, callback_data.page)
    elif callback_data.action == "plans":
        plans = await repo.plans()
        builder = InlineKeyboardBuilder()
        for plan in plans:
            builder.button(text=plan.name, callback_data=SuperBusinessCallback(action="plan", business_id=callback_data.business_id, value=plan.id, page=callback_data.page).pack())
        builder.adjust(1)
        await callback.message.answer(t("sa_choose_plan"), reply_markup=builder.as_markup())
    elif callback_data.action == "plan":
        business = await repo.set_plan(callback_data.business_id, callback_data.value)
        await session.commit()
        if business is None:
            await callback.answer(t("sa_item_missing"), show_alert=True)
            return
        await render(callback.message, session, t, callback_data.page)
        answer_key = "sa_plan_updated"
    elif callback_data.action in {"block", "unblock"}:
        status = "blocked" if callback_data.action == "block" else "active"
        business = await repo.set_status(callback_data.business_id, status)
        await session.commit()
        if business is None:
            await callback.answer(t("sa_item_missing"), show_alert=True)
            return
        if status == "blocked":
            try:
                await bot.send_message(business.owner_tg_id, t("sa_business_blocked_notice", business=business.name))
            except Exception:
                logger.exception("Could not notify blocked business owner", extra={"business_id": business.id})
        await render(callback.message, session, t, callback_data.page)
        answer_key = "sa_status_updated"
    else:
        await callback.answer(t("sa_item_missing"), show_alert=True)
        return
    if answer_key:
        await callback.answer(t(answer_key))
    else:
        await callback.answer()
