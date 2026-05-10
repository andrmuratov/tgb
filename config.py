"""
Конфигурация приложения.

Здесь сосредоточены все настройки, которые читаются из переменных окружения
и/или из файла .env, лежащего рядом со скриптом. Никаких секретов в коде.
"""

from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Пути
# ---------------------------------------------------------------------------
# BASE_DIR — абсолютный путь к корню проекта (директория, где лежит этот файл).
# Использовать ОБЯЗАТЕЛЬНО абсолютные пути для БД и .env: на PythonAnywhere
# относительные пути часто отрабатывают относительно домашней директории
# /home/<username>/, что приводит к появлению дубликатов БД и потере данных.
BASE_DIR: Path = Path(__file__).resolve().parent

# Файл базы данных всегда лежит рядом со скриптом.
DB_PATH: Path = BASE_DIR / "reminders.db"

# .env читаем тоже строго рядом со скриптом, а не из текущей рабочей директории.
load_dotenv(BASE_DIR / ".env")

# ---------------------------------------------------------------------------
# Секреты и настройки
# ---------------------------------------------------------------------------
BOT_TOKEN: str | None = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    # Падаем сразу с понятной ошибкой, а не где-то в недрах aiogram.
    raise RuntimeError(
        "Переменная окружения BOT_TOKEN не задана. "
        "Создайте файл .env рядом с bot.py (см. .env.example) "
        "и пропишите BOT_TOKEN=<токен от @BotFather>."
    )

# Часовой пояс, в котором пользователь вводит дату/время.
#
# Имя переменной «своё» (BOT_TZ), а не стандартное POSIX-«TZ» — потому что
# TZ часто уже прописана в окружении (Docker, cloud-VM в UTC и т.п.). load_dotenv
# по умолчанию не перебивает системные переменные, и настройка из .env может быть
# молча проигнорирована.
# Чтобы изменить — пропишите BOT_TZ в .env (например, BOT_TZ=UTC или BOT_TZ=Asia/Almaty).
_TZ_NAME: str = os.getenv("BOT_TZ", "Europe/Moscow")
try:
    TZ: ZoneInfo = ZoneInfo(_TZ_NAME)
except Exception as exc:  # pragma: no cover
    raise RuntimeError(
        f"Некорректное значение BOT_TZ='{_TZ_NAME}'. "
        f"Используйте имя из tz database (например, Europe/Moscow, UTC). "
        f"Подробности: {exc}"
    ) from exc

# Формат ввода даты/времени, который мы ждём от пользователя.
DATETIME_FORMAT: str = "%d.%m.%Y %H:%M"
DATETIME_HINT: str = "ДД.ММ.ГГГГ ЧЧ:ММ (например, 31.12.2026 23:59)"

# Как часто фоновый планировщик проверяет, не пора ли отправить напоминание.
SCHEDULER_INTERVAL_SECONDS: int = 30

# Повторная отправка неподтверждённых напоминаний.
# 0 = не повторять (отправить один раз и ждать /del), любое значение в
# [MIN_REPEAT_MINUTES, MAX_REPEAT_MINUTES] — раз в столько минут до тех пор,
# пока пользователь не нажмёт «✅ Прочитал».
DEFAULT_REPEAT_MINUTES: int = 5
MIN_REPEAT_MINUTES: int = 1
MAX_REPEAT_MINUTES: int = 1440  # сутки

# URL Telegram Mini App, который бот предлагает по /app. Опциональный —
# если оператор не настроил, /app просто скажет «не настроено».
# Telegram требует, чтобы URL был https://, иначе клиент откажется его открыть.
WEBAPP_URL: str | None = (os.getenv("WEBAPP_URL") or "").strip() or None
if WEBAPP_URL and not WEBAPP_URL.startswith("https://"):
    raise RuntimeError(
        f"WEBAPP_URL должен начинаться с https:// (сейчас: {WEBAPP_URL!r}). "
        "Telegram не открывает Mini Apps по http/без TLS."
    )
