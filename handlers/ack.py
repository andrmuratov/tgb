"""
Обработчик нажатия inline-кнопки «✅ Прочитал».

Кнопка прикрепляется планировщиком к каждому отправленному напоминанию и
несёт callback_data вида "ack:<reminder_id>". Здесь мы:
- извлекаем reminder_id;
- отмечаем напоминание подтверждённым (только если оно принадлежит этому
  пользователю — иначе кнопку могли бы пересылать другим);
- редактируем сообщение, чтобы убрать кнопку и пометить как прочитанное.
"""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message

from database import acknowledge_reminder
from scheduler import ACK_CALLBACK_PREFIX

router = Router(name="ack")
logger = logging.getLogger(__name__)


@router.callback_query(F.data.startswith(ACK_CALLBACK_PREFIX))
async def on_ack(callback: CallbackQuery) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return

    raw_id = callback.data[len(ACK_CALLBACK_PREFIX):]
    try:
        reminder_id = int(raw_id)
    except ValueError:
        logger.warning("Некорректный callback_data для ack: %r", callback.data)
        await callback.answer("Не понял ID. Попробуйте ещё раз.", show_alert=True)
        return

    updated = acknowledge_reminder(reminder_id, callback.from_user.id)

    if not updated:
        # Либо напоминание чужое, либо уже подтверждено — оба случая безопасны.
        await callback.answer("Уже подтверждено.")
    else:
        await callback.answer("Принято! Больше повторять не буду.")

    # Убираем кнопку и подменяем сообщение на «прочитано», чтобы это было
    # видно в истории. edit_text иногда падает (сообщение слишком старое /
    # одинаковое содержимое) — это не критично, просто логируем.
    # Сообщения старше 48 часов приходят как InaccessibleMessage, у которого
    # нет ни html_text, ни edit_text — отсюда isinstance-проверка.
    if isinstance(callback.message, Message):
        original = callback.message.html_text or callback.message.text or ""
        try:
            await callback.message.edit_text(
                f"{original}\n\n<b>✅ Прочитано</b>",
                reply_markup=None,
            )
        except TelegramBadRequest as exc:
            logger.debug("edit_text после ack не удался для #%s: %s", reminder_id, exc)
