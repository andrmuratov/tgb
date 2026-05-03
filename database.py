"""
Слой работы с базой данных SQLite.

Все запросы выполняются через aiosqlite-совместимый стиль, но мы используем
обычный синхронный sqlite3 в run_in_executor — этого более чем достаточно для
бота с одним пользователем-инстансом и небольшой нагрузкой. На PythonAnywhere
free-плана это работает корректно.

Время в БД храним как UTC ISO-8601 строку, чтобы не зависеть от настроек
сервера. Преобразование в локальную TZ выполняется на уровне форматирования.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, NamedTuple

from config import DB_PATH


class Reminder(NamedTuple):
    """Одна запись о напоминании."""

    id: int
    user_id: int
    chat_id: int
    remind_at_utc: datetime  # tz-aware, UTC
    text: str
    is_done: bool


# ---------------------------------------------------------------------------
# Низкоуровневое подключение
# ---------------------------------------------------------------------------
@contextmanager
def _connect(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    """Открывает соединение к SQLite, гарантирует commit/close."""
    # check_same_thread=False, потому что aiogram + APScheduler могут вызывать
    # запросы из разных потоков executor'а.
    conn = sqlite3.connect(
        db_path,
        detect_types=sqlite3.PARSE_DECLTYPES,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Создаёт таблицы, если их ещё нет. Вызывается один раз при старте."""
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id     INTEGER PRIMARY KEY,
                username    TEXT,
                created_at  TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS reminders (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         INTEGER NOT NULL,
                chat_id         INTEGER NOT NULL,
                remind_at_utc   TEXT    NOT NULL,
                text            TEXT    NOT NULL,
                is_done         INTEGER NOT NULL DEFAULT 0,
                created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_reminders_pending
                ON reminders (is_done, remind_at_utc);

            CREATE INDEX IF NOT EXISTS idx_reminders_user
                ON reminders (user_id, is_done, remind_at_utc);
            """
        )


# ---------------------------------------------------------------------------
# Пользователи
# ---------------------------------------------------------------------------
def upsert_user(user_id: int, username: str | None) -> None:
    """Сохраняет/обновляет пользователя, чтобы знать, кто общался с ботом."""
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO users (user_id, username) VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET username = excluded.username
            """,
            (user_id, username),
        )


# ---------------------------------------------------------------------------
# Напоминания
# ---------------------------------------------------------------------------
def add_reminder(
    *,
    user_id: int,
    chat_id: int,
    remind_at_utc: datetime,
    text: str,
) -> int:
    """Создаёт напоминание, возвращает его id."""
    assert remind_at_utc.tzinfo is not None, "remind_at_utc должен быть tz-aware"
    iso = remind_at_utc.astimezone(timezone.utc).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO reminders (user_id, chat_id, remind_at_utc, text)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, chat_id, iso, text),
        )
        return int(cur.lastrowid)


def list_active_reminders(user_id: int) -> list[Reminder]:
    """Возвращает все будущие неотправленные напоминания пользователя."""
    now_utc_iso = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, user_id, chat_id, remind_at_utc, text, is_done
              FROM reminders
             WHERE user_id = ?
               AND is_done = 0
               AND remind_at_utc >= ?
             ORDER BY remind_at_utc ASC
            """,
            (user_id, now_utc_iso),
        ).fetchall()
    return [_row_to_reminder(r) for r in rows]


def delete_reminder(reminder_id: int, user_id: int) -> bool:
    """
    Удаляет напоминание, только если оно принадлежит этому пользователю.
    Возвращает True, если что-то реально было удалено.
    """
    with _connect() as conn:
        cur = conn.execute(
            "DELETE FROM reminders WHERE id = ? AND user_id = ?",
            (reminder_id, user_id),
        )
        return cur.rowcount > 0


def fetch_due_reminders(now_utc: datetime) -> list[Reminder]:
    """
    Возвращает все напоминания, которые пора отправить (время <= now)
    и которые ещё не помечены как выполненные.
    """
    assert now_utc.tzinfo is not None, "now_utc должен быть tz-aware"
    iso = now_utc.astimezone(timezone.utc).isoformat()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, user_id, chat_id, remind_at_utc, text, is_done
              FROM reminders
             WHERE is_done = 0
               AND remind_at_utc <= ?
             ORDER BY remind_at_utc ASC
            """,
            (iso,),
        ).fetchall()
    return [_row_to_reminder(r) for r in rows]


def mark_done(reminder_id: int) -> None:
    """Помечает напоминание как отправленное (вместо физического удаления)."""
    with _connect() as conn:
        conn.execute(
            "UPDATE reminders SET is_done = 1 WHERE id = ?",
            (reminder_id,),
        )


# ---------------------------------------------------------------------------
# Вспомогательное
# ---------------------------------------------------------------------------
def _row_to_reminder(row: sqlite3.Row) -> Reminder:
    """Превращает sqlite3.Row в типизированный Reminder."""
    raw = row["remind_at_utc"]
    # ISO-строка может прийти и без tzinfo (старые записи) — подстрахуемся.
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return Reminder(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        chat_id=int(row["chat_id"]),
        remind_at_utc=dt,
        text=row["text"],
        is_done=bool(row["is_done"]),
    )
