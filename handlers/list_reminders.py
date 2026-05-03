"""
Команда /list — все «живые» напоминания пользователя:
- будущие, ещё не наступившие;
- наступившие, но пока не подтверждённые (бот их сейчас повторяет).
"""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from config import DATETIME_FORMAT, TZ
from database import get_repeat_interval, list_active_reminders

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

    interval = get_repeat_interval(message.from_user.id)
    repeat_status = (
        f"Повторы непрочитанных: раз в {interval} мин."
        if interval > 0
        else "Повторы непрочитанных: выключены"
    )

    now_utc = datetime.now(timezone.utc)
    lines = [f"<b>Ваши напоминания ({TZ.key}):</b>"]
    for r in items:
        local_dt = r.remind_at_utc.astimezone(TZ)
        safe_text = escape(r.text)
        # Если время уже наступило, а ack ещё нет — отметим как «ждёт ответа».
        marker = " ⏳ ждёт подтверждения" if r.remind_at_utc <= now_utc else ""
        lines.append(
            f"• <b>#{r.id}</b> — {local_dt.strftime(DATETIME_FORMAT)} — "
            f"{safe_text}{marker}"
        )
    lines.append("")
    lines.append(repeat_status)
    lines.append(
        "Удалить: <code>/del &lt;ID&gt;</code>. "
        "Изменить интервал повторов: /repeat."
    )
    await message.answer("\n".join(lines))
