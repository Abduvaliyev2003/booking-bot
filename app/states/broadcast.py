from aiogram.fsm.state import State, StatesGroup


class BroadcastFlow(StatesGroup):
    content = State()
    preview = State()
