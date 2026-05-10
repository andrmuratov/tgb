"""
Слой работы с базой данных SQLite.

Используем синхронный sqlite3 — для бота с лёгкой нагрузкой этого достаточно
(на PythonAnywhere free-плана работает корректно).

Время в БД храним как UTC ISO-8601 строку, чтобы не зависеть от настроек
сервера. Преобразование в локальную TZ выполняется на уровне форматирования.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, NamedTuple

from config import DB_PATH, DEFAULT_REPEAT_MINUTES


class Reminder(NamedTuple):
    """Одна запись о напоминании (без джойна с users)."""

    id: int
    user_id: int
    chat_id: int
    remind_at_utc: datetime  # tz-aware, UTC
    text: str
    last_sent_at_utc: datetime | None
    acknowledged_at_utc: datetime | None
    # message_id последнего отправленного ботом сообщения — нужен, чтобы на
    # повторе редактировать старое сообщение, а не слать новое (избегаем спама).
    last_message_id: int | None


class DueReminder(NamedTuple):
    """Кандидат на отправку: Reminder + интервал повтора пользователя."""

    reminder: Reminder
    repeat_interval_minutes: int


# ---------------------------------------------------------------------------
# Низкоуровневое подключение
# ---------------------------------------------------------------------------
@contextmanager
def _connect(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    """Открывает соединение к SQLite, гарантирует commit/close."""
    # check_same_thread=False — aiogram + APScheduler могут вызывать запросы
    # из разных потоков executor'а.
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


def _add_column_if_missing(
    conn: sqlite3.Connection,
    table: str,
    column: str,
    declaration: str,
) -> None:
    """Идемпотентная мини-миграция: ALTER TABLE ADD COLUMN если колонки нет."""
    cur = conn.execute(f"PRAGMA table_info({table})")
    existing = {row["name"] for row in cur.fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def init_db() -> None:
    """Создаёт таблицы и индексы; идемпотентно догоняет схему до актуальной."""
    with _connect() as conn:
        # Базовая схема (создаётся при первом запуске).
        conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS users (
                user_id     INTEGER PRIMARY KEY,
                username    TEXT,
                created_at  TEXT NOT NULL DEFAULT (datetime('now')),
                repeat_interval_minutes INTEGER NOT NULL DEFAULT {DEFAULT_REPEAT_MINUTES}
            );

            CREATE TABLE IF NOT EXISTS reminders (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         INTEGER NOT NULL,
                chat_id         INTEGER NOT NULL,
                remind_at_utc   TEXT    NOT NULL,
                text            TEXT    NOT NULL,
                is_done         INTEGER NOT NULL DEFAULT 0,
                created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
                last_sent_at_utc      TEXT,
                acknowledged_at_utc   TEXT,
                last_message_id       INTEGER
            );
            """
        )

        # Миграция для тех, кто запускал бот на старой схеме.
        _add_column_if_missing(
            conn, "users", "repeat_interval_minutes",
            f"INTEGER NOT NULL DEFAULT {DEFAULT_REPEAT_MINUTES}",
        )
        _add_column_if_missing(conn, "reminders", "last_sent_at_utc", "TEXT")
        _add_column_if_missing(conn, "reminders", "acknowledged_at_utc", "TEXT")
        _add_column_if_missing(conn, "reminders", "last_message_id", "INTEGER")

        # Индексы под текущие запросы. CREATE INDEX IF NOT EXISTS — идемпотентно.
        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_reminders_send
                ON reminders (acknowledged_at_utc, remind_at_utc);

            CREATE INDEX IF NOT EXISTS idx_reminders_user_active
                ON reminders (user_id, acknowledged_at_utc, remind_at_utc);
            """
        )


# ---------------------------------------------------------------------------
# Пользователи
# ---------------------------------------------------------------------------
def upsert_user(user_id: int, username: str | None) -> None:
    """Сохраняет/обновляет пользователя (имя — только для удобства)."""
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO users (user_id, username) VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET username = excluded.username
            """,
            (user_id, username),
        )


def get_repeat_interval(user_id: int) -> int:
    """Возвращает интервал повтора для пользователя (минуты, 0 = без повторов)."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT repeat_interval_minutes FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    if row is None:
        return DEFAULT_REPEAT_MINUTES
    return int(row["repeat_interval_minutes"])


def set_repeat_interval(user_id: int, minutes: int) -> None:
    """Сохраняет интервал повтора (предполагается, что значение уже провалидировано)."""
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO users (user_id, repeat_interval_minutes)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE
                SET repeat_interval_minutes = excluded.repeat_interval_minutes
            """,
            (user_id, minutes),
        )


# ---------------------------------------------------------------------------
# Напоминания: создание и просмотр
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
    """
    Возвращает все «живые» напоминания пользователя — не подтверждённые им.

    Сюда попадают и будущие, и просроченные неподтверждённые (бот их сейчас
    повторяет, поэтому пользователю важно их видеть и иметь возможность
    удалить через /del).
    """
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, user_id, chat_id, remind_at_utc, text,
                   last_sent_at_utc, acknowledged_at_utc, last_message_id
              FROM reminders
             WHERE user_id = ?
               AND acknowledged_at_utc IS NULL
               AND is_done = 0
             ORDER BY remind_at_utc ASC
            """,
            (user_id,),
        ).fetchall()
    return [_row_to_reminder(r) for r in rows]


def delete_reminder(reminder_id: int, user_id: int) -> bool:
    """Удаляет напоминание, только если оно принадлежит пользователю."""
    with _connect() as conn:
        cur = conn.execute(
            "DELETE FROM reminders WHERE id = ? AND user_id = ?",
            (reminder_id, user_id),
        )
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Напоминания: жизненный цикл доставки
# ---------------------------------------------------------------------------
def fetch_due_for_send(now_utc: datetime) -> list[DueReminder]:
    """
    Возвращает кандидатов на отправку: все неподтверждённые напоминания, у
    которых `remind_at_utc <= now`. Решение «слать или ждать» с учётом
    интервала повтора принимается уже в планировщике (так проще, чем тащить
    арифметику с минутами в SQL и SQLite-датами).
    """
    assert now_utc.tzinfo is not None, "now_utc должен быть tz-aware"
    iso = now_utc.astimezone(timezone.utc).isoformat()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT r.id, r.user_id, r.chat_id, r.remind_at_utc, r.text,
                   r.last_sent_at_utc, r.acknowledged_at_utc, r.last_message_id,
                   COALESCE(u.repeat_interval_minutes, ?) AS repeat_interval_minutes
              FROM reminders r
              LEFT JOIN users u ON u.user_id = r.user_id
             WHERE r.acknowledged_at_utc IS NULL
               AND r.is_done = 0
               AND r.remind_at_utc <= ?
             ORDER BY r.remind_at_utc ASC
            """,
            (DEFAULT_REPEAT_MINUTES, iso),
        ).fetchall()
    result: list[DueReminder] = []
    for row in rows:
        result.append(
            DueReminder(
                reminder=_row_to_reminder(row),
                repeat_interval_minutes=int(row["repeat_interval_minutes"]),
            )
        )
    return result


def mark_sent(
    reminder_id: int,
    sent_at_utc: datetime,
    *,
    message_id: int | None = None,
) -> None:
    """Запоминает время последней отправки (и опционально — message_id).

    Если message_id передан, перезаписываем его — используется при первой отправке
    или при fallback'е на send_message, если edit_message_text не удался. Для
    успешного редактирования поле остаётся тем же — передавать None.
    """
    assert sent_at_utc.tzinfo is not None, "sent_at_utc должен быть tz-aware"
    iso = sent_at_utc.astimezone(timezone.utc).isoformat()
    with _connect() as conn:
        if message_id is None:
            conn.execute(
                "UPDATE reminders SET last_sent_at_utc = ? WHERE id = ?",
                (iso, reminder_id),
            )
        else:
            conn.execute(
                """
                UPDATE reminders
                   SET last_sent_at_utc = ?,
                       last_message_id  = ?
                 WHERE id = ?
                """,
                (iso, int(message_id), reminder_id),
            )


def acknowledge_reminder(reminder_id: int, user_id: int) -> bool:
    """
    Помечает напоминание как «прочитано пользователем» — с проверкой
    владения. Возвращает True, если запись была обновлена. Идемпотентно:
    если уже подтверждено, ничего не делает и возвращает False.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            """
            UPDATE reminders
               SET acknowledged_at_utc = ?
             WHERE id = ?
               AND user_id = ?
               AND acknowledged_at_utc IS NULL
            """,
            (now_iso, reminder_id, user_id),
        )
        return cur.rowcount > 0


def acknowledge_reminder_unconditional(reminder_id: int) -> None:
    """
    Помечает напоминание как доставленное «системно» — например, когда
    пользователь заблокировал бота и продолжать слать смысла нет. Без
    проверки владения, но идемпотентно.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute(
            """
            UPDATE reminders
               SET acknowledged_at_utc = COALESCE(acknowledged_at_utc, ?)
             WHERE id = ?
            """,
            (now_iso, reminder_id),
        )


# ---------------------------------------------------------------------------
# Вспомогательное
# ---------------------------------------------------------------------------
def _parse_utc(value: str | None) -> datetime | None:
    if value is None:
        return None
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _row_to_reminder(row: sqlite3.Row) -> Reminder:
    """Превращает sqlite3.Row в типизированный Reminder."""
    remind_at = _parse_utc(row["remind_at_utc"])
    assert remind_at is not None, "remind_at_utc не может быть NULL"
    last_msg = row["last_message_id"] if "last_message_id" in row.keys() else None
    return Reminder(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        chat_id=int(row["chat_id"]),
        remind_at_utc=remind_at,
        text=row["text"],
        last_sent_at_utc=_parse_utc(row["last_sent_at_utc"]),
        acknowledged_at_utc=_parse_utc(row["acknowledged_at_utc"]),
        last_message_id=int(last_msg) if last_msg is not None else None,
    )
