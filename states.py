"""
Состояния FSM для команды /add.

aiogram 3.x использует aiogram.fsm.state.StatesGroup.
"""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class AddReminder(StatesGroup):
    """FSM-состояния пошагового создания напоминания."""

    waiting_for_datetime = State()
    waiting_for_text = State()
