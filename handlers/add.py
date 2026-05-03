"""
Команда /add — пошаговое создание напоминания через FSM.

Шаги:
  1. Пользователь вводит /add.
  2. Бот спрашивает дату/время в формате ДД.ММ.ГГГГ ЧЧ:ММ.
  3. Валидируем формат и проверяем, что время в будущем.
  4. Бот спрашивает текст напоминания.
  5. Сохраняем в БД и подтверждаем.
"""

from __future__ import annotations

from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import DATETIME_FORMAT, DATETIME_HINT, TZ
from database import add_reminder, upsert_user
from states import AddReminder

router = Router(name="add")


# Максимальная длина текста напоминания, чтобы не упереться в лимиты Telegram.
MAX_TEXT_LEN = 1000


@router.message(Command("add"))
async def cmd_add(message: Message, state: FSMContext) -> None:
    """Старт FSM: запрашиваем дату/время."""
    if message.from_user is not None:
        upsert_user(message.from_user.id, message.from_user.username)

    await state.set_state(AddReminder.waiting_for_datetime)
    await message.answer(
        "Когда напомнить?\n"
        f"Введите дату и время в формате <b>{DATETIME_HINT}</b>.\n\n"
        f"Часовой пояс: <b>{TZ.key}</b>.\n"
        "Чтобы прервать — /cancel."
    )


@router.message(AddReminder.waiting_for_datetime, F.text)
async def process_datetime(message: Message, state: FSMContext) -> None:
    """Парсим и валидируем дату/время."""
    text = (message.text or "").strip()

    try:
        # datetime.strptime даёт naive datetime, поэтому привязываем к локальной TZ.
        local_dt = datetime.strptime(text, DATETIME_FORMAT).replace(tzinfo=TZ)
    except ValueError:
        await message.answer(
            "Не понял формат. Нужно так: "
            f"<b>{DATETIME_HINT}</b>.\n"
            "Попробуйте ещё раз или /cancel."
        )
        return

    now_local = datetime.now(TZ)
    if local_dt <= now_local:
        await message.answer(
            "Это время уже в прошлом. Введите будущую дату/время "
            f"в формате <b>{DATETIME_HINT}</b>."
        )
        return

    # Сохраняем UTC ISO в стейт — однозначно и сериализуемо.
    await state.update_data(remind_at_utc=local_dt.astimezone(timezone.utc).isoformat())
    await state.set_state(AddReminder.waiting_for_text)
    await message.answer(
        "Принято. Теперь пришлите <b>текст напоминания</b>.\n"
        f"Максимум {MAX_TEXT_LEN} символов. Чтобы прервать — /cancel."
    )


@router.message(AddReminder.waiting_for_datetime)
async def process_datetime_invalid(message: Message) -> None:
    """Если на этом шаге пришло что-то не текстовое (стикер, фото и т.п.)."""
    await message.answer(
        "Жду дату/время текстом, например: <b>31.12.2026 23:59</b>."
    )


@router.message(AddReminder.waiting_for_text, F.text)
async def process_text(message: Message, state: FSMContext) -> None:
    """Принимаем текст и сохраняем напоминание."""
    text = (message.text or "").strip()
    if not text:
        await message.answer("Текст не может быть пустым. Попробуйте ещё раз или /cancel.")
        return
    if len(text) > MAX_TEXT_LEN:
        await message.answer(
            f"Слишком длинный текст ({len(text)} символов). "
            f"Сократите до {MAX_TEXT_LEN} символов."
        )
        return

    data = await state.get_data()
    remind_at_utc = datetime.fromisoformat(data["remind_at_utc"])
    if remind_at_utc.tzinfo is None:
        remind_at_utc = remind_at_utc.replace(tzinfo=timezone.utc)

    if message.from_user is None:
        await state.clear()
        await message.answer("Не удалось определить пользователя. Повторите /add.")
        return

    reminder_id = add_reminder(
        user_id=message.from_user.id,
        chat_id=message.chat.id,
        remind_at_utc=remind_at_utc,
        text=text,
    )
    await state.clear()

    local_dt = remind_at_utc.astimezone(TZ)
    await message.answer(
        "Готово ✅\n"
        f"Напоминание <b>#{reminder_id}</b> создано на "
        f"<b>{local_dt.strftime(DATETIME_FORMAT)}</b> ({TZ.key}).\n\n"
        "Посмотреть все: /list"
    )


@router.message(AddReminder.waiting_for_text)
async def process_text_invalid(message: Message) -> None:
    """Не текст на шаге ввода текста."""
    await message.answer("Жду <b>текст</b> напоминания обычным сообщением.")
