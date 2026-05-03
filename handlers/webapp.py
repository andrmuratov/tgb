"""
Telegram Mini App: команда /app + обработчик присылаемых из мини-апки данных.

Архитектура — без бэкенда: статический HTML/JS лежит на GitHub Pages,
открывается через Reply-Keyboard кнопку с web_app, форма по сабмиту
делает Telegram.WebApp.sendData(json), бот принимает это как обычное
сообщение с message.web_app_data.

Если оператор не настроил WEBAPP_URL — /app отвечает «не настроено», а
обработчик web_app_data всё равно остаётся (на случай, если в чате
осталась старая клавиатура с кнопкой).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    WebAppInfo,
)

from config import DATETIME_FORMAT, TZ, WEBAPP_URL
from database import add_reminder, upsert_user

router = Router(name="webapp")
logger = logging.getLogger(__name__)


MAX_TEXT_LEN = 1000  # синхронно с handlers/add.py


@router.message(Command("app"))
async def cmd_app(message: Message) -> None:
    """Показывает Reply-Keyboard кнопку, открывающую мини-приложение."""
    if message.from_user is None:
        return
    upsert_user(message.from_user.id, message.from_user.username)

    if not WEBAPP_URL:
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
                    web_app=WebAppInfo(url=WEBAPP_URL),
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

    if not isinstance(payload, dict) or payload.get("kind") != "add_reminder":
        await message.answer(
            "Неизвестный тип данных из мини-приложения. Возможно, обновилась "
            "версия — обновите страницу.",
            reply_markup=ReplyKeyboardRemove(),
        )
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
