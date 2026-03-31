from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.config import Settings
from bot.keyboards import main_menu_keyboard

router = Router()


def _is_cancel_text(message: Message) -> bool:
    return (message.text or "").strip().lower() == "отмена"


@router.message(Command("cancel"))
@router.message(_is_cancel_text)
async def cancel_action(message: Message, state: FSMContext, settings: Settings) -> None:
    has_state = await state.get_state()
    await state.clear()
    is_admin = message.from_user.id in settings.admin_ids

    if has_state:
        await message.answer("Действие отменено.", reply_markup=main_menu_keyboard(is_admin=is_admin))
        return

    await message.answer("Нечего отменять. Выберите действие:", reply_markup=main_menu_keyboard(is_admin=is_admin))


@router.message(Command("myid"))
async def show_my_id(message: Message, settings: Settings) -> None:
    is_admin = message.from_user.id in settings.admin_ids
    await message.answer(
        f"Ваш Telegram ID: <code>{message.from_user.id}</code>\n"
        f"Роль: {'админ' if is_admin else 'пользователь'}"
    )
