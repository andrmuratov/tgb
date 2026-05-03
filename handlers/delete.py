"""
Команда /del <ID> — удаление напоминания пользователя по идентификатору.
"""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from database import delete_reminder

router = Router(name="delete")


@router.message(Command("del"))
async def cmd_del(message: Message, command: CommandObject) -> None:
    if message.from_user is None:
        return

    raw = (command.args or "").strip()
    if not raw:
        await message.answer(
            "Использование: <code>/del &lt;ID&gt;</code>\n"
            "ID можно увидеть в /list."
        )
        return

    # Берём первое слово, чтобы /del 5 текст тоже работал корректно.
    token = raw.split()[0]
    try:
        reminder_id = int(token)
    except ValueError:
        await message.answer("ID должен быть числом. Пример: <code>/del 5</code>")
        return

    ok = delete_reminder(reminder_id, message.from_user.id)
    if ok:
        await message.answer(f"Напоминание <b>#{reminder_id}</b> удалено.")
    else:
        # Не раскрываем, существует ли вообще такой ID у другого пользователя.
        await message.answer(
            f"Не нашёл напоминание <b>#{reminder_id}</b> среди ваших. "
            "Проверьте список: /list"
        )
