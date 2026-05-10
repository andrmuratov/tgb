"""
Команда /repeat — настройка интервала повтора непрочитанных напоминаний.

Поведение:
    /repeat            — показывает текущее значение и подсказку;
    /repeat <N>        — N минут (валидный диапазон в config.py);
    /repeat off | 0    — отключает повторы (отправлять только один раз).
"""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from config import (
    DEFAULT_REPEAT_MINUTES,
    MAX_REPEAT_MINUTES,
    MIN_REPEAT_MINUTES,
)
from database import get_repeat_interval, set_repeat_interval, upsert_user

router = Router(name="repeat")


def _format_state(minutes: int) -> str:
    if minutes <= 0:
        return "повторы <b>выключены</b> — пришлю напоминание один раз"
    return f"раз в <b>{minutes}</b> мин."


@router.message(Command("repeat"))
async def cmd_repeat(message: Message, command: CommandObject) -> None:
    if message.from_user is None:
        return

    # Гарантируем строку в users (новая запись с дефолтом, если первый запуск).
    upsert_user(message.from_user.id, message.from_user.username)

    raw = (command.args or "").strip().lower()

    # Без аргументов — показываем текущее значение.
    if not raw:
        current = get_repeat_interval(message.from_user.id)
        await message.answer(
            f"Сейчас {_format_state(current)}\n\n"
            f"Изменить: <code>/repeat 5</code> (раз в 5 минут), "
            f"<code>/repeat off</code> (без повторов).\n"
            f"Допустимый диапазон: {MIN_REPEAT_MINUTES}..{MAX_REPEAT_MINUTES} мин."
        )
        return

    # Выключение повторов.
    if raw in {"off", "0", "выкл", "нет"}:
        set_repeat_interval(message.from_user.id, 0)
        await message.answer(
            "Окей, повторы выключены. Каждое напоминание буду присылать один раз."
        )
        return

    # Числовое значение.
    try:
        minutes = int(raw)
    except ValueError:
        await message.answer(
            "Не понял. Передайте число минут (например, <code>/repeat 5</code>) "
            "или <code>/repeat off</code>."
        )
        return

    if minutes < MIN_REPEAT_MINUTES or minutes > MAX_REPEAT_MINUTES:
        await message.answer(
            f"Интервал должен быть в диапазоне "
            f"<b>{MIN_REPEAT_MINUTES}..{MAX_REPEAT_MINUTES}</b> минут "
            f"(или <code>off</code>)."
        )
        return

    set_repeat_interval(message.from_user.id, minutes)
    await message.answer(
        f"Готово ✅ Теперь буду повторять {_format_state(minutes)} "
        f"до тех пор, пока вы не нажмёте «✅ Прочитал»."
    )


@router.message(Command("settings"))
async def cmd_settings(message: Message) -> None:
    """Алиас /settings — пока единственная настройка это /repeat."""
    if message.from_user is None:
        return
    upsert_user(message.from_user.id, message.from_user.username)
    current = get_repeat_interval(message.from_user.id)
    await message.answer(
        "<b>Настройки</b>\n"
        f"• Повторы непрочитанных напоминаний: {_format_state(current)}\n\n"
        "Изменить: <code>/repeat &lt;минут&gt;</code> или <code>/repeat off</code>."
    )
