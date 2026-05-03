"""
Фоновый планировщик: раз в SCHEDULER_INTERVAL_SECONDS забирает из БД
наступившие неподтверждённые напоминания, рассылает их с inline-кнопкой
«✅ Прочитал» и обновляет `last_sent_at_utc`.

Если пользователь не подтверждает прочтение, бот будет повторять отправку
каждые `users.repeat_interval_minutes` минут (0 = только один раз).

AsyncIOScheduler живёт в том же event loop, что и aiogram.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from html import escape

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import SCHEDULER_INTERVAL_SECONDS
from database import (
    DueReminder,
    acknowledge_reminder_unconditional,
    fetch_due_for_send,
    mark_sent,
)

logger = logging.getLogger(__name__)


# Префикс callback_data для кнопки подтверждения. Парсер в handlers/ack.py
# рассчитывает на формат "ack:<reminder_id>".
ACK_CALLBACK_PREFIX = "ack:"


def _build_ack_keyboard(reminder_id: int) -> InlineKeyboardMarkup:
    """Inline-кнопка под напоминанием для подтверждения прочтения."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Прочитал",
                    callback_data=f"{ACK_CALLBACK_PREFIX}{reminder_id}",
                )
            ]
        ]
    )


def _should_send_now(due: DueReminder, now_utc: datetime) -> bool:
    """
    Проверяет, пора ли отправлять (или переотправлять) напоминание.

    Логика:
    - Если ещё ни разу не отправляли — пора.
    - Если отправляли и interval = 0 — больше не шлём (один выстрел).
    - Иначе шлём, когда с момента последней отправки прошло >= interval минут.
    """
    last = due.reminder.last_sent_at_utc
    if last is None:
        return True
    if due.repeat_interval_minutes <= 0:
        return False
    elapsed = now_utc - last
    return elapsed >= timedelta(minutes=due.repeat_interval_minutes)


async def _send_due_reminders(bot: Bot) -> None:
    """Один тик планировщика."""
    now_utc = datetime.now(timezone.utc)

    try:
        candidates = fetch_due_for_send(now_utc)
    except Exception:
        logger.exception("Не удалось получить список напоминаний")
        return

    for due in candidates:
        if not _should_send_now(due, now_utc):
            continue

        r = due.reminder
        repeat_hint = (
            f"\n\n<i>Если увидели — нажмите «✅ Прочитал». "
            f"Иначе пришлю снова через {due.repeat_interval_minutes} мин.</i>"
            if due.repeat_interval_minutes > 0
            else ""
        )
        text = f"🔔 <b>Напоминание</b>\n\n{escape(r.text)}{repeat_hint}"

        try:
            await bot.send_message(
                chat_id=r.chat_id,
                text=text,
                reply_markup=_build_ack_keyboard(r.id),
            )
        except TelegramForbiddenError:
            # Пользователь заблокировал бота / удалил чат — слать дальше бессмысленно.
            logger.warning(
                "Не могу отправить напоминание #%s (chat_id=%s): доступ запрещён, "
                "помечаю acknowledged и прекращаю повторы",
                r.id, r.chat_id,
            )
            try:
                acknowledge_reminder_unconditional(r.id)
            except Exception:
                logger.exception("Не удалось пометить напоминание #%s acknowledged", r.id)
            continue
        except TelegramAPIError:
            logger.exception("Telegram API error при отправке напоминания #%s", r.id)
            # Не обновляем last_sent_at — попробуем ещё раз на следующем тике.
            continue
        except Exception:
            logger.exception("Неожиданная ошибка при отправке напоминания #%s", r.id)
            continue

        try:
            mark_sent(r.id, now_utc)
        except Exception:
            logger.exception("Не удалось обновить last_sent_at_utc для #%s", r.id)


def setup_scheduler(bot: Bot) -> AsyncIOScheduler:
    """Создаёт и стартует AsyncIOScheduler с одним повторяющимся джобом."""
    scheduler = AsyncIOScheduler(timezone=timezone.utc)
    scheduler.add_job(
        _send_due_reminders,
        trigger="interval",
        seconds=SCHEDULER_INTERVAL_SECONDS,
        kwargs={"bot": bot},
        id="send_due_reminders",
        max_instances=1,
        coalesce=True,                                # если предыдущий тик задержался — не копим очередь.
        next_run_time=datetime.now(timezone.utc),     # первый прогон сразу при старте.
    )
    scheduler.start()
    logger.info(
        "Планировщик запущен: проверка каждые %s сек.",
        SCHEDULER_INTERVAL_SECONDS,
    )
    return scheduler
