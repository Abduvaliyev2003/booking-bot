from aiogram.fsm.state import State, StatesGroup


class BookingFlow(StatesGroup):
    service = State()
    staff = State()
    day = State()
    slot = State()
    confirm = State()
    cancel_confirm = State()
