"""Єдині функції перетворення часу транспортної мережі."""
from .errors import ScheduleError


def _parse(value: str, fields: int) -> int:
    """Перевіряє формат і діапазони компонентів часу."""
    try:
        parts = [int(part) for part in value.strip().split(":")]
        if len(parts) != fields or parts[0] < 0 or any(not 0 <= x < 60 for x in parts[1:]):
            raise ValueError
    except ValueError:
        raise ScheduleError(f"Некоректний час: '{value}'") from None
    return parts[0] * 60 + parts[1]


def gtfs_to_minutes(value: str) -> int:
    """Перетворює HH:MM:SS на хвилини, відкидаючи секунди."""
    return _parse(value, 3)


def hhmm_to_minutes(value: str) -> int:
    """Перетворює HH:MM на хвилини, включно з годинами понад 24."""
    return _parse(value, 2)


def minutes_to_hhmm(minutes: float) -> str:
    """Форматує хвилини без переходу через опівніч."""
    hours, mins = divmod(int(round(minutes)), 60)
    return f"{hours:02d}:{mins:02d}"
