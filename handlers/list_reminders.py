"""
Команда /list — список активных напоминаний пользователя.
"""

from __future__ import annotations

from html import escape

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from config import DATETIME_FORMAT, TZ
from database import list_active_reminders

router = Router(name="list")


@router.message(Command("list"))
async def cmd_list(message: Message) -> None:
    if message.from_user is None:
        return

    items = list_active_reminders(message.from_user.id)
    if not items:
        await message.answer(
            "У вас пока нет активных напоминаний.\n"
            "Создайте новое командой /add."
        )
        return

    lines = [f"<b>Ваши напоминания ({TZ.key}):</b>"]
    for r in items:
        local_dt = r.remind_at_utc.astimezone(TZ)
        # escape, чтобы текст пользователя не сломал parse_mode=HTML.
        safe_text = escape(r.text)
        lines.append(
            f"• <b>#{r.id}</b> — {local_dt.strftime(DATETIME_FORMAT)} — {safe_text}"
        )
    lines.append("\nУдалить: <code>/del &lt;ID&gt;</code>")
    await message.answer("\n".join(lines))
