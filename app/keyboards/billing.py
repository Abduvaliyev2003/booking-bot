from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.db.models import Plan
from app.utils.i18n import Translator


class BillingCallback(CallbackData, prefix="bill"):
    action: str
    plan_id: int = 0


def upgrade_keyboard(t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=t("billing_upgrade_button"), callback_data=BillingCallback(action="plans").pack())
    return builder.as_markup()


def plans_keyboard(plans: list[Plan], t: Translator) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=t("billing_compare_button"), callback_data=BillingCallback(action="plans").pack())
    for plan in plans:
        if plan.name == "Free":
            continue
        builder.button(text=t("billing_buy_plan", plan=plan.name), callback_data=BillingCallback(action="buy", plan_id=plan.id).pack())
    builder.button(text=t("billing_history_button"), callback_data=BillingCallback(action="history").pack())
    builder.adjust(1)
    return builder.as_markup()
