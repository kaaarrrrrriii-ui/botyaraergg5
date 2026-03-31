from __future__ import annotations

from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import joinedload

from bot.config import Settings
from bot.keyboards import admin_panel_keyboard, masters_keyboard, slots_keyboard
from bot.models import AvailableSlot, Booking, Master, PortfolioItem, TelegramUser
from bot.states import AdminStates
from bot.utils import parse_slot_datetime

router = Router()


def _is_admin(user_id: int, settings: Settings) -> bool:
    return user_id in settings.admin_ids


def _extract_id(data: str, prefix: str) -> int | None:
    if not data.startswith(prefix):
        return None
    try:
        return int(data.split(":", 1)[1])
    except (TypeError, ValueError):
        return None


async def _get_masters(session: AsyncSession) -> list[tuple[int, str]]:
    result = await session.execute(select(Master.id, Master.name).order_by(Master.name))
    return [(row[0], row[1]) for row in result.all()]


@router.message(Command("admin"))
async def open_admin_panel(message: Message, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id, settings):
        await message.answer("Доступ запрещен.")
        return
    await state.clear()
    await message.answer("Админ-панель:", reply_markup=admin_panel_keyboard())


@router.message(F.text == "Админ-панель")
async def open_admin_panel_from_button(message: Message, settings: Settings, state: FSMContext) -> None:
    await open_admin_panel(message, settings, state)


@router.callback_query(F.data == "admin:add_master")
async def admin_add_master_start(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_master_name)
    await callback.message.answer("Введите имя мастера:")
    await callback.answer()


@router.message(AdminStates.waiting_master_name, F.text)
async def admin_add_master_save(
    message: Message,
    state: FSMContext,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(message.from_user.id, settings):
        await message.answer("Доступ запрещен.")
        return

    name = message.text.strip()
    if not name:
        await message.answer("Имя не может быть пустым. Введите имя мастера:")
        return

    async with session_maker() as session:
        result = await session.execute(select(Master).where(func.lower(Master.name) == name.lower()))
        exists = result.scalar_one_or_none()
        if exists:
            await message.answer("Такой мастер уже есть. Введите другое имя:")
            return

        session.add(Master(name=name))
        await session.commit()

    await state.clear()
    await message.answer(f"Мастер {name} добавлен.", reply_markup=admin_panel_keyboard())


@router.callback_query(F.data == "admin:add_slot")
async def admin_add_slot_start(
    callback: CallbackQuery,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    async with session_maker() as session:
        masters = await _get_masters(session)

    if not masters:
        await callback.message.answer("Сначала добавьте мастера.")
        await callback.answer()
        return

    await callback.message.answer(
        "Выберите мастера для добавления слота:",
        reply_markup=masters_keyboard(masters, "admin_add_slot_master"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_add_slot_master:"))
async def admin_add_slot_choose_master(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    master_id = _extract_id(callback.data, "admin_add_slot_master:")
    if master_id is None:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    await state.set_state(AdminStates.waiting_slot_datetime)
    await state.update_data(master_id=master_id)
    await callback.message.answer("Введите дату и время в формате ДД.ММ.ГГГГ ЧЧ:ММ\nНапример: 05.04.2026 14:30")
    await callback.answer()


@router.message(AdminStates.waiting_slot_datetime, F.text)
async def admin_add_slot_save(
    message: Message,
    state: FSMContext,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(message.from_user.id, settings):
        await message.answer("Доступ запрещен.")
        return

    slot_dt = parse_slot_datetime(message.text)
    if slot_dt is None:
        await message.answer("Неверный формат. Используйте ДД.ММ.ГГГГ ЧЧ:ММ")
        return
    if slot_dt <= datetime.now():
        await message.answer("Дата должна быть в будущем.")
        return

    data = await state.get_data()
    master_id = data.get("master_id")
    if master_id is None:
        await state.clear()
        await message.answer("Не удалось определить мастера. Начните заново через /admin.")
        return

    async with session_maker() as session:
        master = await session.get(Master, master_id)
        if master is None:
            await state.clear()
            await message.answer("Мастер не найден. Начните заново через /admin.")
            return

        result = await session.execute(
            select(AvailableSlot).where(
                AvailableSlot.master_id == master_id,
                AvailableSlot.starts_at == slot_dt,
            )
        )
        duplicate = result.scalar_one_or_none()
        if duplicate:
            await message.answer("Такой слот уже существует. Введите другую дату:")
            return

        session.add(AvailableSlot(master_id=master_id, starts_at=slot_dt))
        await session.commit()

    await state.clear()
    await message.answer(
        f"Слот добавлен: {slot_dt:%d.%m.%Y %H:%M} ({master.name}).",
        reply_markup=admin_panel_keyboard(),
    )


@router.callback_query(F.data == "admin:delete_slot")
async def admin_delete_slot_start(
    callback: CallbackQuery,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    async with session_maker() as session:
        masters = await _get_masters(session)

    if not masters:
        await callback.message.answer("Список мастеров пуст.")
        await callback.answer()
        return

    await callback.message.answer(
        "Выберите мастера для удаления слота:",
        reply_markup=masters_keyboard(masters, "admin_del_slot_master"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_del_slot_master:"))
async def admin_delete_slot_choose_master(
    callback: CallbackQuery,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    master_id = _extract_id(callback.data, "admin_del_slot_master:")
    if master_id is None:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    async with session_maker() as session:
        result = await session.execute(
            select(AvailableSlot.id, AvailableSlot.starts_at)
            .outerjoin(Booking, Booking.slot_id == AvailableSlot.id)
            .where(
                AvailableSlot.master_id == master_id,
                AvailableSlot.starts_at >= datetime.now(),
                Booking.id.is_(None),
            )
            .order_by(AvailableSlot.starts_at)
        )
        slots = [(row[0], row[1]) for row in result.all()]

    if not slots:
        await callback.message.answer("У мастера нет свободных слотов для удаления.")
        await callback.answer()
        return

    await callback.message.answer(
        "Выберите слот для удаления:",
        reply_markup=slots_keyboard(slots, "admin_del_slot"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_del_slot:"))
async def admin_delete_slot_confirm(
    callback: CallbackQuery,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    slot_id = _extract_id(callback.data, "admin_del_slot:")
    if slot_id is None:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    async with session_maker() as session:
        result = await session.execute(
            select(AvailableSlot)
            .options(joinedload(AvailableSlot.master), joinedload(AvailableSlot.booking))
            .where(AvailableSlot.id == slot_id)
        )
        slot = result.scalar_one_or_none()
        if slot is None:
            await callback.message.answer("Слот не найден.")
            await callback.answer()
            return
        if slot.booking is not None:
            await callback.message.answer("Этот слот уже занят, удалить нельзя.")
            await callback.answer()
            return

        slot_text = f"{slot.starts_at:%d.%m.%Y %H:%M} ({slot.master.name})"
        await session.delete(slot)
        await session.commit()

    await callback.message.answer(f"Слот удален: {slot_text}", reply_markup=admin_panel_keyboard())
    await callback.answer()


@router.callback_query(F.data == "admin:add_portfolio")
async def admin_add_portfolio_start(
    callback: CallbackQuery,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    async with session_maker() as session:
        masters = await _get_masters(session)

    if not masters:
        await callback.message.answer("Сначала добавьте мастера.")
        await callback.answer()
        return

    await callback.message.answer(
        "Выберите мастера для портфолио:",
        reply_markup=masters_keyboard(masters, "admin_add_portfolio_master"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_add_portfolio_master:"))
async def admin_add_portfolio_choose_master(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    master_id = _extract_id(callback.data, "admin_add_portfolio_master:")
    if master_id is None:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    await state.set_state(AdminStates.waiting_portfolio_photo)
    await state.update_data(master_id=master_id)
    await callback.message.answer("Отправьте фото для портфолио. Можно добавить подпись в тексте фото.")
    await callback.answer()


@router.message(AdminStates.waiting_portfolio_photo, F.photo)
async def admin_add_portfolio_save(
    message: Message,
    state: FSMContext,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(message.from_user.id, settings):
        await message.answer("Доступ запрещен.")
        return

    data = await state.get_data()
    master_id = data.get("master_id")
    if master_id is None:
        await state.clear()
        await message.answer("Не удалось определить мастера. Начните заново через /admin.")
        return

    photo_file_id = message.photo[-1].file_id
    caption = message.caption

    async with session_maker() as session:
        master = await session.get(Master, master_id)
        if master is None:
            await state.clear()
            await message.answer("Мастер не найден. Начните заново через /admin.")
            return

        session.add(
            PortfolioItem(
                master_id=master_id,
                photo_file_id=photo_file_id,
                caption=caption,
            )
        )
        await session.commit()

    await state.clear()
    await message.answer(f"Фото добавлено в портфолио мастера {master.name}.", reply_markup=admin_panel_keyboard())


@router.message(AdminStates.waiting_portfolio_photo)
async def admin_add_portfolio_wrong_content(message: Message) -> None:
    await message.answer("Нужно отправить именно фото.")


@router.callback_query(F.data == "admin:delete_portfolio")
async def admin_delete_portfolio_start(
    callback: CallbackQuery,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    async with session_maker() as session:
        masters = await _get_masters(session)

    if not masters:
        await callback.message.answer("Список мастеров пуст.")
        await callback.answer()
        return

    await callback.message.answer(
        "Выберите мастера:",
        reply_markup=masters_keyboard(masters, "admin_del_portfolio_master"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_del_portfolio_master:"))
async def admin_delete_portfolio_choose_master(
    callback: CallbackQuery,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    master_id = _extract_id(callback.data, "admin_del_portfolio_master:")
    if master_id is None:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    async with session_maker() as session:
        result = await session.execute(
            select(PortfolioItem.id, PortfolioItem.caption, PortfolioItem.created_at)
            .where(PortfolioItem.master_id == master_id)
            .order_by(PortfolioItem.created_at.desc())
            .limit(30)
        )
        items = result.all()

    if not items:
        await callback.message.answer("У этого мастера нет работ в портфолио.")
        await callback.answer()
        return

    builder = InlineKeyboardBuilder()
    for item_id, caption, created_at in items:
        short_caption = (caption or "").strip()[:20]
        if short_caption:
            label = f"{created_at:%d.%m} | {short_caption}"
        else:
            label = f"{created_at:%d.%m} | Работа #{item_id}"
        builder.button(text=label, callback_data=f"admin_del_portfolio:{item_id}")
    builder.adjust(1)

    await callback.message.answer("Выберите элемент портфолио для удаления:", reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("admin_del_portfolio:"))
async def admin_delete_portfolio_confirm(
    callback: CallbackQuery,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    item_id = _extract_id(callback.data, "admin_del_portfolio:")
    if item_id is None:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    async with session_maker() as session:
        item = await session.get(PortfolioItem, item_id)
        if item is None:
            await callback.message.answer("Элемент портфолио не найден.")
            await callback.answer()
            return
        await session.delete(item)
        await session.commit()

    await callback.message.answer("Элемент портфолио удален.", reply_markup=admin_panel_keyboard())
    await callback.answer()


@router.callback_query(F.data == "admin:view_bookings")
async def admin_view_bookings(
    callback: CallbackQuery,
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    async with session_maker() as session:
        result = await session.execute(
            select(Booking)
            .options(
                joinedload(Booking.master),
                joinedload(Booking.slot),
                joinedload(Booking.user),
            )
            .join(Booking.slot)
            .where(AvailableSlot.starts_at >= datetime.now())
            .order_by(AvailableSlot.starts_at)
        )
        bookings = list(result.scalars().all())

    if not bookings:
        await callback.message.answer("Пока нет актуальных записей.")
        await callback.answer()
        return

    lines = ["Ближайшие записи:"]
    for booking in bookings:
        user: TelegramUser = booking.user
        if user.username:
            user_name = f"@{user.username}"
        else:
            user_name = user.full_name or f"ID {user.tg_id}"
        lines.append(
            f"• {booking.slot.starts_at:%d.%m.%Y %H:%M} | {booking.master.name} | {user_name} | {booking.phone}"
        )

    await callback.message.answer("\n".join(lines))
    await callback.answer()
