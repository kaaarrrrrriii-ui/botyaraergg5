from __future__ import annotations

from datetime import datetime
from typing import Iterable

from aiogram.types import (
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder


def main_menu_keyboard(is_admin: bool = False) -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.button(text="Записаться")
    builder.button(text="Портфолио")
    builder.button(text="Мои записи")
    if is_admin:
        builder.button(text="Админ-панель")
        builder.adjust(2, 1, 1)
    else:
        builder.adjust(2, 1)
    return builder.as_markup(resize_keyboard=True)


def contact_request_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Отправить номер телефона", request_contact=True)],
            [KeyboardButton(text="Отмена")],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def remove_keyboard() -> ReplyKeyboardRemove:
    return ReplyKeyboardRemove()


def masters_keyboard(
    masters: Iterable[tuple[int, str]],
    callback_prefix: str,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for master_id, master_name in masters:
        builder.button(text=master_name, callback_data=f"{callback_prefix}:{master_id}")
    builder.adjust(1)
    return builder.as_markup()


def slots_keyboard(slots: Iterable[tuple[int, datetime]], callback_prefix: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for slot_id, starts_at in slots:
        builder.button(
            text=starts_at.strftime("%d.%m.%Y %H:%M"),
            callback_data=f"{callback_prefix}:{slot_id}",
        )
    builder.adjust(1)
    return builder.as_markup()


def admin_panel_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Добавить мастера", callback_data="admin:add_master")
    builder.button(text="Добавить свободный слот", callback_data="admin:add_slot")
    builder.button(text="Удалить свободный слот", callback_data="admin:delete_slot")
    builder.button(text="Добавить в портфолио", callback_data="admin:add_portfolio")
    builder.button(text="Удалить из портфолио", callback_data="admin:delete_portfolio")
    builder.button(text="Посмотреть записи", callback_data="admin:view_bookings")
    builder.adjust(1)
    return builder.as_markup()
