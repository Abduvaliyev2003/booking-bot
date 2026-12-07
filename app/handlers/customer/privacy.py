from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.keyboards.inline import language_keyboard
from app.repositories.customer import CustomerRepository
from app.utils.i18n import Translator

router = Router(name="customer_privacy")


@router.message(Command("language"))
@router.message(F.text, lambda message, t: message.text == t("menu_language"))
async def language(message: Message, business: Business | None, t: Translator) -> None:
    if business is None:
        await message.answer(t("language_requires_business"))
        return
    await message.answer(t("choose_language"), reply_markup=language_keyboard(t))


@router.message(Command("deleteme"))
async def delete_prompt(message: Message, business: Business | None, t: Translator) -> None:
    if business is None:
        await message.answer(t("customer_data_no_business"))
        return
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=t("delete_confirm"), callback_data="privacy:delete"),
        InlineKeyboardButton(text=t("delete_cancel"), callback_data="privacy:cancel"),
    ]])
    await message.answer(t("delete_confirm_prompt"), reply_markup=markup)


@router.callback_query(F.data.startswith("privacy:"))
async def delete_action(callback: CallbackQuery, session: AsyncSession, business: Business | None, t: Translator) -> None:
    if callback.data == "privacy:cancel":
        await callback.message.answer(t("delete_cancelled"))
    elif business is None:
        await callback.answer(t("customer_data_no_business"), show_alert=True)
        return
    elif await CustomerRepository(session).anonymize(business.id, callback.from_user.id):
        await session.commit()
        await callback.message.answer(t("customer_data_deleted"))
    else:
        await callback.message.answer(t("customer_data_missing"))
    await callback.answer()


