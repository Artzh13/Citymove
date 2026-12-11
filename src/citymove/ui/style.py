"""Кольори й підписи інтерфейсу."""
from typing import Any

from ..domain import Route


TRANSPORT_STYLES: dict[str, dict[str, Any]] = {
    "Метро": {"color": "#e11d48", "width": 4.5, "z": 4},
    "Трамвай": {"color": "#ea580c", "width": 3.0, "z": 3},
    "Тролейбус": {"color": "#059669", "width": 2.2, "z": 2},
    "Автобус": {"color": "#2563eb", "width": 1.6, "z": 1},
}


DEFAULT_STYLE: dict[str, Any] = {"color": "#64748b", "width": 1.5, "z": 0}


CANVAS_BG: str = "#f8fafc"


STOP_OUTLINE: str = "#0f172a"


STOP_FILL: str = "#ffffff"


STOP_HUB_FILL: str = "#fef08a"


HIGHLIGHT_COLOR: str = "#d97706"


HIGHLIGHT_ROUTE_COLOR: str = "#dc2626"


JOURNEY_COLOR: str = "#7c3aed"


ORIGIN_COLOR: str = "#16a34a"


LABEL_COLOR: str = "#0f172a"


TRANSPORT_PLURALS: dict[str, str] = {
    "Метро": "Метро",
    "Трамвай": "Трамваї",
    "Тролейбус": "Тролейбуси",
    "Автобус": "Автобуси",
}


WEEKDAY_NAMES: tuple[str, ...] = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд")


HINT_TEXT = ("💡 Клікніть на зупинку для перегляду маршрутів або оберіть пару зупинок "
             "(звідки -> куди) для пошуку шляху.")


def transport_name(route: Route) -> str:
    """Назва виду транспорту маршруту («Автобус», «Трамвай»…) або порожній рядок."""
    return route.transport.name() if hasattr(route.transport, "name") else ""
