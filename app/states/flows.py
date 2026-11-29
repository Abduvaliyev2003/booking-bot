from aiogram.fsm.state import State, StatesGroup


class RegisterFlow(StatesGroup):
    name = State()
    phone = State()
    timezone = State()


class ServiceFlow(StatesGroup):
    name = State()
    price = State()
    duration = State()


class StaffFlow(StatesGroup):
    name = State()
    service_id = State()


class RemoveServiceFlow(StatesGroup):
    service_id = State()
