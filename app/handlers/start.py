from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart, Filter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.keyboards.inline import language_keyboard
from app.keyboards.reply import contact_keyboard, main_menu_keyboard
from app.keyboards.admin import admin_menu_keyboard
from app.services.start import StartService
from app.utils.phone import normalize_uzbek_phone
from app.utils.i18n import Translator, translator
from app.repositories.business_user import BusinessUserRepository
from app.states.admin import RegisterBusinessFlow
from zoneinfo import ZoneInfo
from aiogram.utils.keyboard import InlineKeyboardBuilder

router = Router(name="start")


class MainMenuActionFilter(Filter):
    async def __call__(self, message: Message, t: Translator) -> bool:
        return message.text == t("menu_language")


@router.message(CommandStart())
async def start(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    session: AsyncSession,
    business: Business | None,
    t: Translator,
) -> None:
    slug = command.args
    if not slug:
        await state.clear()
        service = StartService(session)
        visits = await service.businesses_for_customer(message.from_user.id)
        admins = await BusinessUserRepository(session).businesses_for_user(message.from_user.id)
        builder = InlineKeyboardBuilder()
        builder.button(text=t("start_customer_button"), callback_data="home:customer")
        builder.button(text=t("start_owner_button"), callback_data="home:owner")
        builder.button(text=t("help_button"), callback_data="home:help")
        if admins:
            builder.button(text=t("start_admin_button"), callback_data="home:admin")
        for business, _customer, last_visit in visits:
            if last_visit:
                date_text = last_visit.astimezone(ZoneInfo(business.timezone)).strftime("%d.%m.%Y")
                label = t("start_recent_business_with_visit", name=business.name, date=date_text)
            else:
                label = t("start_recent_business", name=business.name)
            builder.button(text=label, callback_data=f"home:business:{business.slug}")
        builder.adjust(1)
        await message.answer(t("start_intro"), reply_markup=builder.as_markup())
        return
    if business is None:
        await state.clear()
        await message.answer(t("business_missing"))
        return
    await state.update_data(business_id=business.id, business_slug=business.slug)
    service = StartService(session)
    customer = await service.customer(business.id, message.from_user.id)
    if customer is None:
        await message.answer(t("choose_language"), reply_markup=language_keyboard(t))
        return
    await state.update_data(language=customer.language)
    await message.answer(t("greeting", business=business.name), reply_markup=main_menu_keyboard(t))


@router.callback_query(F.data.startswith("home:"))
async def home_action(callback: CallbackQuery, state: FSMContext, session: AsyncSession, t: Translator) -> None:
    action = callback.data.removeprefix("home:")
    if action == "customer":
        await callback.message.answer(t("customer_howto"), parse_mode="HTML")
    elif action == "help":
        from app.handlers.help import send_help
        await send_help(callback.message, session, callback.from_user.id, t)
    elif action == "owner":
        if await BusinessUserRepository(session).owner_has_business(callback.from_user.id):
            await callback.message.answer(t("admin_owner_exists"))
        else:
            await state.clear()
            await state.set_state(RegisterBusinessFlow.name)
            await callback.message.answer(t("admin_register_name"))
    elif action == "admin":
        businesses = await BusinessUserRepository(session).businesses_for_user(callback.from_user.id)
        if businesses:
            business = businesses[0]
            await state.update_data(business_id=business.id, business_slug=business.slug)
            await callback.message.answer(t("admin_menu_title"), reply_markup=admin_menu_keyboard(t))
    elif action.startswith("business:"):
        slug = action.split(":", 1)[1]
        business = await StartService(session).business_by_slug(slug)
        if business is None:
            await callback.answer(t("business_missing"), show_alert=True)
            return
        else:
            await state.clear()
            await state.update_data(business_id=business.id, business_slug=business.slug)
            customer = await StartService(session).customer(business.id, callback.from_user.id)
            if customer is None:
                await callback.message.answer(t("choose_language"), reply_markup=language_keyboard(t))
            else:
                await state.update_data(language=customer.language)
                await callback.message.answer(t("greeting", business=business.name), reply_markup=main_menu_keyboard(t))
    await callback.answer()


@router.callback_query(lambda c: c.data and c.data.startswith("lang:"))
async def choose_language(callback: CallbackQuery, state: FSMContext, session: AsyncSession, business: Business | None, t: Translator) -> None:
    lang = callback.data.split(":", 1)[1]
    if lang not in {"uz", "ru"}:
        await callback.answer(t("selection_invalid"), show_alert=True)
        return
    if business is None:
        await callback.answer(t("business_missing"), show_alert=True)
        return
    await state.update_data(language=lang)
    selected_t = translator(lang)
    if await StartService(session).customer(business.id, callback.from_user.id):
        await StartService(session).update_customer_profile(business.id, callback.from_user.id, language=lang)
        await session.commit()
        await callback.message.answer(selected_t("language_changed"))
    else:
        await callback.message.answer(selected_t("language_saved"))
        await callback.message.answer(selected_t("contact_prompt"), reply_markup=contact_keyboard(selected_t))
    await callback.answer()


@router.message(F.contact)
async def save_customer_contact(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    business: Business | None,
    t: Translator,
) -> None:
    data = await state.get_data()
    if business is None or not data.get("language"):
        await message.answer(t("start_link"))
        return
    if message.contact.user_id != message.from_user.id:
        await message.answer(t("phone_required"))
        return
    try:
        phone = normalize_uzbek_phone(message.contact.phone_number)
    except ValueError:
        await message.answer(t("phone_invalid"))
        return
    await StartService(session).save_customer_contact(
        business_id=business.id,
        tg_id=message.from_user.id,
        name=message.from_user.full_name,
        phone=phone,
        language=data["language"],
    )
    await state.update_data(language=data["language"])
    await message.answer(t("customer_saved"))
    await message.answer(t("greeting", business=business.name), reply_markup=main_menu_keyboard(t))


@router.message(MainMenuActionFilter())
async def menu_coming_soon(message: Message, business: Business | None, t: Translator) -> None:
    if business is None:
        await message.answer(t("language_requires_business"))
        return
    await message.answer(t("choose_language"), reply_markup=language_keyboard(t))
