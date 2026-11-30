from aiogram.fsm.state import State, StatesGroup


class RegisterBusinessFlow(StatesGroup):
    name = State()
    phone = State()
    timezone_custom = State()
    confirm = State()


class ServiceAdminFlow(StatesGroup):
    add_name = State()
    add_price = State()
    add_duration = State()
    edit_name = State()
    edit_price = State()
    edit_duration = State()


class StaffAdminFlow(StatesGroup):
    name = State()
    select_services = State()


class ScheduleAdminFlow(StatesGroup):
    start_time = State()
    end_time = State()
    day_off_date = State()
    day_off_reason = State()


class AdminCustomerFlow(StatesGroup):
    search = State()
