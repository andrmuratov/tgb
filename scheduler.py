"""
Фоновый планировщик: раз в SCHEDULER_INTERVAL_SECONDS забирает из БД
наступившие неподтверждённые напоминания, рассылает их с inline-кнопкой
«✅ Прочитал» и обновляет `last_sent_at_utc`.

Если пользователь не подтверждает прочтение, бот будет повторять отправку
каждые `users.repeat_interval_minutes` минут (0 = только один раз).

Чтобы не спамить чат, на повторе бот не шлёт новое сообщение, а
**редактирует то же самое** через `edit_message_text` (Telegram показывает
у такого сообщения метку «edited» и не присылает push-уведомление). Если
редактирование невозможно (пользователь удалил сообщение, прошло >48ч и
т.п.) — аккуратно откатываемся на отправку нового сообщения.

AsyncIOScheduler живёт в том же event loop, что и aiogram.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from html import escape

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import SCHEDULER_INTERVAL_SECONDS, TZ
from database import (
    DueReminder,
    Reminder,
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


def _build_text(
    reminder: Reminder,
    repeat_interval_minutes: int,
    *,
    now_utc: datetime,
    is_repeat: bool,
) -> str:
    """Текст напоминания — базовый или с пометкой о повторе.

    На первом отправлении показываем стандартный текст с подсказкой о повторах.
    На повторе сверху добавляем строку «🔁 ждёт подтверждения · повтор HH:MM»,
    чтобы пользователь, открыв чат, понял, что бот всё ещё ждёт.
    """
    body = escape(reminder.text)

    if is_repeat:
        local_time = now_utc.astimezone(TZ).strftime("%H:%M")
        head = (
            "🔔 <b>Напоминание</b>  "
            f"<i>· 🔁 ждёт подтверждения, обновлено в {local_time}</i>"
        )
    else:
        head = "🔔 <b>Напоминание</b>"

    if repeat_interval_minutes > 0:
        tail = (
            f"\n\n<i>Если увидели — нажмите «✅ Прочитал». "
            f"Иначе обновлю это сообщение через {repeat_interval_minutes} мин.</i>"
        )
    else:
        tail = ""

    return f"{head}\n\n{body}{tail}"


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


async def _send_new(
    bot: Bot,
    reminder: Reminder,
    text: str,
    now_utc: datetime,
) -> bool:
    """Шлёт новое сообщение и сохраняет его message_id. True при успехе."""
    try:
        msg: Message = await bot.send_message(
            chat_id=reminder.chat_id,
            text=text,
            reply_markup=_build_ack_keyboard(reminder.id),
        )
    except TelegramForbiddenError:
        logger.warning(
            "Не могу отправить напоминание #%s (chat_id=%s): доступ запрещён, "
            "помечаю acknowledged и прекращаю повторы",
            reminder.id, reminder.chat_id,
        )
        try:
            acknowledge_reminder_unconditional(reminder.id)
        except Exception:
            logger.exception(
                "Не удалось пометить напоминание #%s acknowledged", reminder.id,
            )
        return False
    except TelegramAPIError:
        logger.exception(
            "Telegram API error при отправке напоминания #%s", reminder.id,
        )
        return False
    except Exception:
        logger.exception(
            "Неожиданная ошибка при отправке напоминания #%s", reminder.id,
        )
        return False

    try:
        mark_sent(reminder.id, now_utc, message_id=msg.message_id)
    except Exception:
        logger.exception(
            "Не удалось обновить last_sent_at_utc/message_id для #%s",
            reminder.id,
        )
    return True


async def _try_edit(
    bot: Bot,
    reminder: Reminder,
    text: str,
    now_utc: datetime,
) -> bool:
    """Пытается отредактировать существующее сообщение.

    True — успешно отредактировано (включая случай «текст не изменился» —
    нам этого достаточно, чтобы не отправлять копию). False — не получилось,
    надо отправить новое.
    """
    if reminder.last_message_id is None:
        return False

    try:
        await bot.edit_message_text(
            chat_id=reminder.chat_id,
            message_id=reminder.last_message_id,
            text=text,
            reply_markup=_build_ack_keyboard(reminder.id),
        )
    except TelegramForbiddenError:
        logger.warning(
            "Не могу редактировать напоминание #%s (chat_id=%s): доступ запрещён, "
            "помечаю acknowledged и прекращаю повторы",
            reminder.id, reminder.chat_id,
        )
        try:
            acknowledge_reminder_unconditional(reminder.id)
        except Exception:
            logger.exception(
                "Не удалось пометить напоминание #%s acknowledged", reminder.id,
            )
        # Возвращаем True, чтобы не пытаться слать новое — пользователь нас заблокировал.
        return True
    except TelegramBadRequest as exc:
        msg = (exc.message or "").lower()
        # «message is not modified» — текст совпал. Это не ошибка: мы просто
        # обновляем метку времени отправки и считаем, что цикл прошёл.
        if "message is not modified" in msg:
            try:
                mark_sent(reminder.id, now_utc)
            except Exception:
                logger.exception(
                    "Не удалось обновить last_sent_at_utc для #%s", reminder.id,
                )
            return True
        # «message to edit not found», «message can't be edited»,
        # «message identifier is not specified», «MESSAGE_ID_INVALID» и т.п.
        # → старое сообщение недоступно, откатываемся на send_message.
        logger.info(
            "Не получилось отредактировать напоминание #%s (msg_id=%s): %s. "
            "Откатываюсь на отправку нового.",
            reminder.id, reminder.last_message_id, exc.message,
        )
        return False
    except TelegramAPIError:
        logger.exception(
            "Telegram API error при редактировании напоминания #%s", reminder.id,
        )
        # Не пытаемся слать новое в этот тик — попробуем на следующем.
        return True
    except Exception:
        logger.exception(
            "Неожиданная ошибка при редактировании напоминания #%s", reminder.id,
        )
        return True

    # Успешный edit — обновляем только время; message_id не трогаем.
    try:
        mark_sent(reminder.id, now_utc)
    except Exception:
        logger.exception(
            "Не удалось обновить last_sent_at_utc для #%s", reminder.id,
        )
    return True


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
        is_repeat = r.last_message_id is not None and r.last_sent_at_utc is not None
        text = _build_text(
            r,
            due.repeat_interval_minutes,
            now_utc=now_utc,
            is_repeat=is_repeat,
        )

        if is_repeat:
            edited = await _try_edit(bot, r, text, now_utc)
            if edited:
                continue
            # Старое сообщение недоступно — отправляем новое и
            # пишем поверх первой подсказки (не пугаем пользователя «повтор»),
            # т.к. это фактически новый «первый» месседж.
            text = _build_text(
                r,
                due.repeat_interval_minutes,
                now_utc=now_utc,
                is_repeat=False,
            )

        await _send_new(bot, r, text, now_utc)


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
