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

from config import BOT_TOKEN
from database import init_db
from handlers import get_main_router
from scheduler import setup_scheduler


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

    # 3. Запускаем фоновый планировщик отправки напоминаний.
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
