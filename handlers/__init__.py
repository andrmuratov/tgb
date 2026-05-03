"""Пакет с роутерами aiogram (по одному файлу на команду/группу команд)."""

from aiogram import Router

from . import ack, add, common, delete, list_reminders, repeat, webapp


def get_main_router() -> Router:
    """Собирает все роутеры в один корневой и возвращает его."""
    root = Router(name="root")
    # Порядок важен только если хендлеры пересекаются по фильтрам.
    root.include_router(common.router)
    root.include_router(add.router)
    root.include_router(list_reminders.router)
    root.include_router(delete.router)
    root.include_router(repeat.router)
    root.include_router(webapp.router)
    root.include_router(ack.router)
    return root


__all__ = ["get_main_router"]
