"""
Точка входа Telegram-бота «Напоминалки».

Запуск:
    python bot.py

Перед запуском рядом с этим файлом должен лежать .env с BOT_TOKEN.
"""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from config import BOT_TOKEN, WEBAPP_URL
from database import init_db
from handlers import get_main_router
from scheduler import setup_scheduler


def _build_bot_commands() -> list[BotCommand]:
    """Команды для меню «/». /app показываем только если WEBAPP_URL настроен."""
    cmds: list[BotCommand] = [
        BotCommand(command="add",    description="Создать напоминание"),
        BotCommand(command="list",   description="Список активных напоминаний"),
        BotCommand(command="del",    description="Удалить напоминание по ID"),
        BotCommand(command="repeat", description="Интервал повторов непрочитанных"),
    ]
    if WEBAPP_URL:
        cmds.append(BotCommand(
            command="app", description="Открыть мини-приложение",
        ))
    cmds.extend([
        BotCommand(command="info",   description="О боте и авторе"),
        BotCommand(command="help",   description="Справка по командам"),
        BotCommand(command="cancel", description="Прервать текущий ввод"),
        BotCommand(command="start",  description="Перезапуск / приветствие"),
    ])
    return cmds


BOT_COMMANDS: list[BotCommand] = _build_bot_commands()


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )
    # aiogram очень болтлив на DEBUG, оставляем INFO.
    logging.getLogger("aiogram").setLevel(logging.INFO)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


async def main() -> None:
    _configure_logging()
    logger = logging.getLogger("reminder_bot")

    # 1. Готовим БД (создаём таблицы при первом запуске).
    init_db()

    # 2. Создаём Bot и Dispatcher.
    #    parse_mode=HTML — мы используем теги <b>, <code> в ответах.
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(get_main_router())

    # 3. Регистрируем команды в Telegram — они появятся в меню «/».
    #    Telegram кэширует список, поэтому обновлять нужно при каждом старте.
    await bot.set_my_commands(BOT_COMMANDS)

    # 4. Запускаем фоновый планировщик отправки напоминаний.
    scheduler = setup_scheduler(bot)

    logger.info("Бот стартует. Жмём polling...")
    try:
        # drop_pending_updates=True — не отвечаем на сообщения, накопившиеся
        # пока бот лежал. Уберите, если такое поведение не нужно.
        await dp.start_polling(bot, drop_pending_updates=True)
    finally:
        logger.info("Останавливаю бота...")
        scheduler.shutdown(wait=False)
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        # Чистый выход по Ctrl+C, без уродливого traceback.
        pass
