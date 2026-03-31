from __future__ import annotations

from datetime import datetime

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import joinedload

from bot.config import Settings
from bot.keyboards import (
    contact_request_keyboard,
    main_menu_keyboard,
    masters_keyboard,
    slots_keyboard,
)
from bot.models import AvailableSlot, Booking, Master, PortfolioItem, TelegramUser
from bot.states import BookingStates
from bot.utils import normalize_phone

router = Router()


async def _get_masters(session: AsyncSession) -> list[tuple[int, str]]:
    result = await session.execute(select(Master.id, Master.name).order_by(Master.name))
    return [(row[0], row[1]) for row in result.all()]


def _extract_id(data: str, prefix: str) -> int | None:
    if not data.startswith(prefix):
        return None
    try:
        return int(data.split(":", 1)[1])
    except (TypeError, ValueError):
        return None


@router.message(CommandStart())
async def start(message: Message, settings: Settings) -> None:
    text = (
        "Привет! Я бот для записи к мастерам.\n"
        "Выберите действие в меню ниже."
    )
    is_admin = message.from_user.id in settings.admin_ids
    await message.answer(text, reply_markup=main_menu_keyboard(is_admin=is_admin))


@router.message(F.text == "Записаться")
async def choose_master_for_booking(
    message: Message,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    async with session_maker() as session:
        masters = await _get_masters(session)

    if not masters:
        await message.answer("Пока нет мастеров. Напишите администратору.")
        return

    await message.answer(
        "Выберите мастера:",
        reply_markup=masters_keyboard(masters, "book_master"),
    )


@router.callback_query(F.data.startswith("book_master:"))
async def show_available_slots(
    callback: CallbackQuery,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    master_id = _extract_id(callback.data, "book_master:")
    if master_id is None:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    async with session_maker() as session:
        master = await session.get(Master, master_id)
        if master is None:
            await callback.answer("Мастер не найден", show_alert=True)
            return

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
        await callback.message.answer(f"У мастера {master.name} пока нет свободных дат.")
        await callback.answer()
        return

    await callback.message.answer(
        f"Свободные даты мастера {master.name}:",
        reply_markup=slots_keyboard(slots, "book_slot"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("book_slot:"))
async def request_phone_for_booking(
    callback: CallbackQuery,
    state: FSMContext,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    slot_id = _extract_id(callback.data, "book_slot:")
    if slot_id is None:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    async with session_maker() as session:
        result = await session.execute(
            select(AvailableSlot)
            .options(joinedload(AvailableSlot.master))
            .outerjoin(Booking, Booking.slot_id == AvailableSlot.id)
            .where(
                AvailableSlot.id == slot_id,
                AvailableSlot.starts_at >= datetime.now(),
                Booking.id.is_(None),
            )
        )
        slot = result.scalars().first()

    if slot is None:
        await callback.answer("Этот слот уже занят или недоступен", show_alert=True)
        return

    await state.update_data(slot_id=slot.id)
    await state.set_state(BookingStates.waiting_phone)
    await callback.message.answer(
        f"Вы выбрали {slot.starts_at:%d.%m.%Y %H:%M} у мастера {slot.master.name}.\n"
        "Отправьте номер телефона кнопкой ниже или введите вручную (например, +79991234567).",
        reply_markup=contact_request_keyboard(),
    )
    await callback.answer()


async def _save_booking(
    message: Message,
    phone: str,
    state: FSMContext,
    session_maker: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    is_admin = message.from_user.id in settings.admin_ids
    data = await state.get_data()
    slot_id = data.get("slot_id")
    if slot_id is None:
        await state.clear()
        await message.answer(
            "Не удалось найти выбранный слот. Начните запись заново.",
            reply_markup=main_menu_keyboard(is_admin=is_admin),
        )
        return

    async with session_maker() as session:
        result = await session.execute(
            select(AvailableSlot)
            .options(joinedload(AvailableSlot.master))
            .outerjoin(Booking, Booking.slot_id == AvailableSlot.id)
            .where(
                AvailableSlot.id == slot_id,
                AvailableSlot.starts_at >= datetime.now(),
                Booking.id.is_(None),
            )
        )
        slot = result.scalars().first()
        if slot is None:
            await state.clear()
            await message.answer("Этот слот уже недоступен. Выберите другой.", reply_markup=main_menu_keyboard(is_admin=is_admin))
            return

        from_user = message.from_user
        full_name = " ".join(part for part in [from_user.first_name, from_user.last_name] if part).strip() or None
        user_result = await session.execute(select(TelegramUser).where(TelegramUser.tg_id == from_user.id))
        db_user = user_result.scalar_one_or_none()
        if db_user is None:
            db_user = TelegramUser(
                tg_id=from_user.id,
                username=from_user.username,
                full_name=full_name,
                phone=phone,
            )
            session.add(db_user)
            await session.flush()
        else:
            db_user.username = from_user.username
            db_user.full_name = full_name
            db_user.phone = phone

        session.add(
            Booking(
                user_id=db_user.id,
                master_id=slot.master_id,
                slot_id=slot.id,
                phone=phone,
            )
        )
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            await state.clear()
            await message.answer(
                "Этот слот только что заняли. Попробуйте выбрать другой.",
                reply_markup=main_menu_keyboard(is_admin=is_admin),
            )
            return

    await state.clear()
    await message.answer(
        f"Готово! Вы записаны к мастеру {slot.master.name} на {slot.starts_at:%d.%m.%Y %H:%M}.\n"
        f"Контактный номер: {phone}",
        reply_markup=main_menu_keyboard(is_admin=is_admin),
    )


@router.message(BookingStates.waiting_phone, F.contact)
async def save_booking_from_contact(
    message: Message,
    state: FSMContext,
    session_maker: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    if message.contact.user_id and message.contact.user_id != message.from_user.id:
        await message.answer("Пожалуйста, отправьте ваш собственный контакт или введите номер вручную.")
        return
    phone = normalize_phone(message.contact.phone_number)
    if phone is None:
        await message.answer("Не смог распознать номер. Отправьте его в формате +79991234567.")
        return
    await _save_booking(message, phone, state, session_maker, settings)


@router.message(BookingStates.waiting_phone, F.text)
async def save_booking_from_text(
    message: Message,
    state: FSMContext,
    session_maker: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    phone = normalize_phone(message.text)
    if phone is None:
        await message.answer("Введите корректный номер: +79991234567")
        return
    await _save_booking(message, phone, state, session_maker, settings)


@router.message(F.text == "Портфолио")
async def choose_master_for_portfolio(
    message: Message,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    async with session_maker() as session:
        masters = await _get_masters(session)

    if not masters:
        await message.answer("Пока нет мастеров и портфолио.")
        return

    await message.answer(
        "Выберите мастера, чтобы посмотреть портфолио:",
        reply_markup=masters_keyboard(masters, "portfolio_master"),
    )


@router.callback_query(F.data.startswith("portfolio_master:"))
async def show_portfolio(
    callback: CallbackQuery,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    master_id = _extract_id(callback.data, "portfolio_master:")
    if master_id is None:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    async with session_maker() as session:
        master = await session.get(Master, master_id)
        if master is None:
            await callback.answer("Мастер не найден", show_alert=True)
            return

        result = await session.execute(
            select(PortfolioItem)
            .where(PortfolioItem.master_id == master_id)
            .order_by(PortfolioItem.created_at.desc())
            .limit(20)
        )
        items = list(result.scalars().all())

    if not items:
        await callback.message.answer(f"У мастера {master.name} пока пустое портфолио.")
        await callback.answer()
        return

    await callback.message.answer(f"Портфолио мастера {master.name}:")
    for item in items:
        await callback.message.answer_photo(
            photo=item.photo_file_id,
            caption=item.caption or "",
        )
    await callback.answer()


@router.message(F.text == "Мои записи")
async def show_my_bookings(
    message: Message,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    async with session_maker() as session:
        user_result = await session.execute(select(TelegramUser).where(TelegramUser.tg_id == message.from_user.id))
        db_user = user_result.scalar_one_or_none()
        if db_user is None:
            await message.answer("У вас пока нет записей.")
            return

        result = await session.execute(
            select(Booking)
            .options(joinedload(Booking.master), joinedload(Booking.slot))
            .join(Booking.slot)
            .where(
                Booking.user_id == db_user.id,
                AvailableSlot.starts_at >= datetime.now(),
            )
            .order_by(AvailableSlot.starts_at)
        )
        bookings = list(result.scalars().all())

    if not bookings:
        await message.answer("У вас нет актуальных записей.")
        return

    lines = ["Ваши записи:"]
    for booking in bookings:
        lines.append(f"• {booking.slot.starts_at:%d.%m.%Y %H:%M} — {booking.master.name}, {booking.phone}")
    await message.answer("\n".join(lines))
