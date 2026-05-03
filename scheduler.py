"""
Фоновый планировщик: раз в SCHEDULER_INTERVAL_SECONDS забирает из БД
все наступившие напоминания, рассылает их пользователям и помечает как
выполненные.

Используем APScheduler.AsyncIOScheduler — он живёт в том же event loop,
что и aiogram, поэтому никакого ручного ThreadPool не требуется.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from html import escape

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import SCHEDULER_INTERVAL_SECONDS
from database import fetch_due_reminders, mark_done

logger = logging.getLogger(__name__)


async def _send_due_reminders(bot: Bot) -> None:
    """
    Один тик планировщика: достаём всё, что пора, и отправляем.

    Если Telegram вернул ошибку (например, пользователь заблокировал бота),
    всё равно помечаем напоминание как выполненное, чтобы не зацикливаться
    на нём бесконечно.
    """
    now_utc = datetime.now(timezone.utc)
    try:
        due = fetch_due_reminders(now_utc)
    except Exception:
        logger.exception("Не удалось получить список напоминаний")
        return

    for r in due:
        text = (
            "🔔 <b>Напоминание</b>\n\n"
            f"{escape(r.text)}"
        )
        try:
            await bot.send_message(chat_id=r.chat_id, text=text)
        except TelegramForbiddenError:
            # Пользователь заблокировал бота / удалил чат.
            logger.warning(
                "Не могу отправить напоминание #%s (chat_id=%s): доступ запрещён",
                r.id,
                r.chat_id,
            )
        except TelegramAPIError:
            logger.exception(
                "Telegram API error при отправке напоминания #%s", r.id
            )
        except Exception:
            logger.exception(
                "Неожиданная ошибка при отправке напоминания #%s", r.id
            )

        # Помечаем как выполненное независимо от исхода (лог сохранён).
        try:
            mark_done(r.id)
        except Exception:
            logger.exception(
                "Не удалось пометить напоминание #%s как выполненное", r.id
            )


def setup_scheduler(bot: Bot) -> AsyncIOScheduler:
    """Создаёт и стартует AsyncIOScheduler. Возвращает его, чтобы корректно остановить."""
    scheduler = AsyncIOScheduler(timezone=timezone.utc)
    scheduler.add_job(
        _send_due_reminders,
        trigger="interval",
        seconds=SCHEDULER_INTERVAL_SECONDS,
        kwargs={"bot": bot},
        id="send_due_reminders",
        max_instances=1,
        coalesce=True,  # если предыдущий тик задержался — не копим очередь.
        next_run_time=datetime.now(timezone.utc),  # первый прогон сразу при старте.
    )
    scheduler.start()
    logger.info(
        "Планировщик запущен: проверка каждые %s сек.",
        SCHEDULER_INTERVAL_SECONDS,
    )
    return scheduler
