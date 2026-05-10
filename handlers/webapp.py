"""
Telegram Mini App: команда /app + обработчик присылаемых из мини-апки данных.

Архитектура — без бэкенда: статический HTML/JS лежит на GitHub Pages,
открывается через Reply-Keyboard кнопку с web_app, форма по сабмиту
делает Telegram.WebApp.sendData(json), бот принимает это как обычное
сообщение с message.web_app_data.

Поддерживаемые kind у payload (поле в верхнеуровневом JSON):
- "add_reminder"         — создать напоминание (date, time, text)
- "set_repeat_interval"  — изменить интервал повторов (minutes)

Если оператор не настроил WEBAPP_URL — /app отвечает «не настроено», а
обработчик web_app_data всё равно остаётся (на случай, если в чате
осталась старая клавиатура с кнопкой).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlencode, urlsplit, urlunsplit

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    WebAppInfo,
)

from config import (
    DATETIME_FORMAT,
    MAX_REPEAT_MINUTES,
    MIN_REPEAT_MINUTES,
    TZ,
    WEBAPP_URL,
)
from database import (
    add_reminder,
    get_repeat_interval,
    set_repeat_interval,
    upsert_user,
)

router = Router(name="webapp")
logger = logging.getLogger(__name__)


MAX_TEXT_LEN = 1000  # синхронно с handlers/add.py


def _build_webapp_url(user_id: int) -> str | None:
    """Добавляет к WEBAPP_URL ?repeat=N, чтобы мини-апка предзаполнила настройку."""
    if not WEBAPP_URL:
        return None
    try:
        repeat = get_repeat_interval(user_id)
    except Exception:
        logger.exception("Не удалось получить repeat_interval для %s", user_id)
        return WEBAPP_URL

    parts = urlsplit(WEBAPP_URL)
    # Сохраняем уже существующие параметры (если оператор их прописал в .env),
    # но перезаписываем repeat — он у нас источник правды.
    existing = []
    if parts.query:
        for chunk in parts.query.split("&"):
            if not chunk:
                continue
            key = chunk.split("=", 1)[0]
            if key == "repeat":
                continue
            existing.append(chunk)
    existing.append(urlencode({"repeat": repeat}))
    new_query = "&".join(existing)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))


@router.message(Command("app"))
async def cmd_app(message: Message) -> None:
    """Показывает Reply-Keyboard кнопку, открывающую мини-приложение."""
    if message.from_user is None:
        return
    upsert_user(message.from_user.id, message.from_user.username)

    url = _build_webapp_url(message.from_user.id)
    if url is None:
        await message.answer(
            "Мини-приложение пока не настроено оператором бота.\n"
            "Создавайте напоминания командой /add."
        )
        return

    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(
                    text="📝 Создать через мини-приложение",
                    web_app=WebAppInfo(url=url),
                )
            ]
        ],
        resize_keyboard=True,
        # one_time_keyboard=True убирает клавиатуру после первого нажатия,
        # чтобы поле ввода не было загромождено постоянно.
        one_time_keyboard=True,
        input_field_placeholder="Жмите кнопку ниже",
    )
    await message.answer(
        "Откройте мини-приложение и заполните форму. "
        "После «Создать» оно закроется и вы вернётесь сюда.",
        reply_markup=keyboard,
    )


async def _handle_set_repeat_interval(message: Message, payload: dict) -> None:
    """Обрабатывает payload из настроек мини-апки."""
    if message.from_user is None:
        return
    minutes = payload.get("minutes")
    try:
        minutes_int = int(minutes)
    except (TypeError, ValueError):
        await message.answer(
            "Неверный интервал из мини-приложения.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    if minutes_int != 0 and not (MIN_REPEAT_MINUTES <= minutes_int <= MAX_REPEAT_MINUTES):
        await message.answer(
            f"Интервал должен быть 0 (выключено) или от {MIN_REPEAT_MINUTES} "
            f"до {MAX_REPEAT_MINUTES} минут.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    set_repeat_interval(message.from_user.id, minutes_int)
    if minutes_int == 0:
        await message.answer(
            "Готово ✅ Повторы выключены — буду присылать напоминание один раз.",
            reply_markup=ReplyKeyboardRemove(),
        )
    else:
        await message.answer(
            f"Готово ✅ Интервал повторов: <b>{minutes_int} мин</b>.\n"
            "Если не нажмёте «✅ Прочитал», бот будет редактировать то же сообщение "
            "до подтверждения.",
            reply_markup=ReplyKeyboardRemove(),
        )


async def _handle_add_reminder(message: Message, payload: dict) -> None:
    """Обрабатывает создание напоминания из мини-апки (kind=add_reminder)."""
    if message.from_user is None:
        return

    date = str(payload.get("date") or "").strip()
    time = str(payload.get("time") or "").strip()
    text = str(payload.get("text") or "").strip()

    # Парсим дату/время в часовом поясе бота — поведение совпадает с /add.
    try:
        local_dt = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    except ValueError:
        await message.answer(
            f"Дата/время из мини-приложения не парсятся: "
            f"<code>{escape(date)}</code> <code>{escape(time)}</code>. "
            "Попробуйте ещё раз через /app или /add.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    if not text:
        await message.answer(
            "Текст напоминания пустой. Попробуйте ещё раз через /app или /add.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return
    if len(text) > MAX_TEXT_LEN:
        await message.answer(
            f"Текст слишком длинный ({len(text)} символов). "
            f"Сократите до {MAX_TEXT_LEN}.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    now_local = datetime.now(TZ)
    if local_dt <= now_local:
        await message.answer(
            "Время напоминания уже в прошлом — отправьте новое через /app.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    reminder_id = add_reminder(
        user_id=message.from_user.id,
        chat_id=message.chat.id,
        remind_at_utc=local_dt.astimezone(timezone.utc),
        text=text,
    )

    await message.answer(
        "Готово ✅\n"
        f"Напоминание <b>#{reminder_id}</b> создано на "
        f"<b>{local_dt.strftime(DATETIME_FORMAT)}</b> ({TZ.key}).\n\n"
        "Посмотреть все: /list",
        reply_markup=ReplyKeyboardRemove(),
    )


@router.message(F.web_app_data)
async def on_web_app_data(message: Message) -> None:
    """Обрабатывает payload из Telegram.WebApp.sendData()."""
    if message.from_user is None or message.web_app_data is None:
        return

    raw = message.web_app_data.data
    upsert_user(message.from_user.id, message.from_user.username)

    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("Невалидный JSON из web_app_data: %r", raw[:200])
        await message.answer(
            "Не понял данные из мини-приложения. Попробуйте ещё раз или /add.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    if not isinstance(payload, dict):
        await message.answer(
            "Неизвестный формат данных из мини-приложения.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    kind = payload.get("kind")
    if kind == "add_reminder":
        await _handle_add_reminder(message, payload)
    elif kind == "set_repeat_interval":
        await _handle_set_repeat_interval(message, payload)
    else:
        await message.answer(
            "Неизвестный тип данных из мини-приложения. Возможно, обновилась "
            "версия — обновите страницу.",
            reply_markup=ReplyKeyboardRemove(),
        )
