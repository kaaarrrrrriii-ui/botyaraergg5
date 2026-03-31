from aiogram.fsm.state import State, StatesGroup


class BookingStates(StatesGroup):
    waiting_phone = State()


class AdminStates(StatesGroup):
    waiting_master_name = State()
    waiting_slot_datetime = State()
    waiting_portfolio_photo = State()
