from aiogram.fsm.state import State, StatesGroup


class ReviewFlow(StatesGroup):
    comment = State()
