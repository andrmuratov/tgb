"""
Общие команды: /start, /help, /cancel.
"""

from __future__ import annotations

from html import escape

from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import DATETIME_HINT, TZ, WEBAPP_URL
from database import upsert_user

router = Router(name="common")


_APP_HELP_LINE = "• /app — создать напоминание через мини-приложение\n" if WEBAPP_URL else ""

HELP_TEXT = (
    "<b>Бот «Напоминалки»</b>\n\n"
    "Я помогу не забыть о делах. Все времена — в часовом поясе "
    f"<b>{TZ.key}</b>.\n\n"
    "<b>Команды:</b>\n"
    "• /add — создать напоминание (введёте дату/время, потом текст)\n"
    f"{_APP_HELP_LINE}"
    "• /list — список ваших активных напоминаний\n"
    "• /del &lt;ID&gt; — удалить напоминание по ID из /list\n"
    "• /repeat — как часто повторять неподтверждённые\n"
    "• /info — о боте и авторе\n"
    "• /cancel — прервать текущий ввод\n"
    "• /help — это сообщение\n\n"
    "Под каждым пришедшим напоминанием будет кнопка «✅ Прочитал». "
    "Пока вы её не нажмёте — бот будет повторять напоминание раз в N мин. "
    "Интервал настраивается через /repeat.\n\n"
    f"<b>Формат даты:</b> {DATETIME_HINT}"
)


INFO_TEXT = (
    "ℹ️ <b>О боте</b>\n\n"
    "Это простой бот-напоминалка. Вы говорите ему, о чём и когда "
    "напомнить — в нужный момент он присылает сообщение сразу в этот чат. "
    "Никаких внешних сервисов и регистраций — всё лежит в Telegram.\n\n"
    "<b>Для чего это нужно:</b>\n"
    "• не забыть про встречу, звонок или дедлайн;\n"
    "• поднять из головы рутинные дела («в 16:00 полив цветы»);\n"
    "• сделать «будильник» на разовое событие без сторонних приложений.\n\n"
    "<b>Как пользоваться:</b>\n"
    "1. /add — введите дату/время, потом текст напоминания.\n"
    "2. /list — посмотреть все будущие напоминания.\n"
    "3. /del &lt;ID&gt; — удалить ненужное.\n"
    "4. Когда придёт напоминание — нажмите «✅ Прочитал», иначе бот "
    "будет присылать его снова (интервал настраивается через /repeat).\n\n"
    "Сделан в качестве пет-проекта. Муратов Андрей @m203ac, "
    "если нашли баги, то можете написать мне в личные сообщения, исправлю."
)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    """Приветствие. Регистрируем пользователя в БД и сбрасываем FSM."""
    await state.clear()
    if message.from_user is not None:
        upsert_user(message.from_user.id, message.from_user.username)

    # full_name приходит из Telegram (first_name + last_name) и может содержать
    # <, >, &, поэтому экранируем перед вставкой в HTML-сообщение.
    name = escape(message.from_user.full_name) if message.from_user else "друг"
    await message.answer(
        f"Привет, {name}! 👋\n\n{HELP_TEXT}",
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    """Справка по командам."""
    await message.answer(HELP_TEXT)


@router.message(Command("info"))
async def cmd_info(message: Message) -> None:
    """Описание бота и контакт автора."""
    # disable_web_page_preview — чтобы @m203ac не разворачивался в карточку.
    await message.answer(INFO_TEXT, disable_web_page_preview=True)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    """Прерывает любую FSM-цепочку (например, начатый /add)."""
    current = await state.get_state()
    if current is None:
        await message.answer("Нечего отменять. Наберите /add, чтобы начать.")
        return
    await state.clear()
    await message.answer("Окей, отменил. Текущая операция прервана.")
