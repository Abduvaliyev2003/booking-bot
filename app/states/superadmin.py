from aiogram.fsm.state import State, StatesGroup


class ManualGrantFlow(StatesGroup):
    business_id = State()
    months = State()
    amount_som = State()
