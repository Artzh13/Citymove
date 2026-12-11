"""Конфігурація CityMove з перевіркою типів і значень."""
import json
import logging
import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from .log import ROOT, logger


DEFAULT_CONFIG_PATH: Path = ROOT / "config.json"


@dataclass(frozen=True)
class Settings:
    """
    Параметри застосунку з config.json (замість глобального словника CONFIG).

    Один екземпляр створює точка входу і передає його далі (Composition Root),
    тому Singleton не потрібен.

    Атрибути:
        transfer_penalty_min: штраф за пересадку у хвилинах (>= 0).
        walking_speed_kmh: швидкість ходьби пішки, км/год (> 0).
        max_walking_distance_m: найбільша відстань пішохідного переходу, м (>= 0).
        default_feed_path: шлях до GTFS-фіда (відносно кореня репозиторію або абсолютний).
        log_level: рівень логування у файл (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        center: координати центру міста (широта, довгота).
    """

    transfer_penalty_min: float = 5.0
    walking_speed_kmh: float = 4.5
    max_walking_distance_m: float = 800.0
    default_feed_path: str = "data/gtfs_static"
    log_level: str = "INFO"
    center: tuple[float, float] = (50.4501, 30.5234)

    def __post_init__(self) -> None:
        """Перевіряє значення; некоректне значення викликає ValueError."""
        for name in ("transfer_penalty_min", "walking_speed_kmh", "max_walking_distance_m"):
            value = getattr(self, name)
            is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
            if not is_number or not math.isfinite(value):
                raise ValueError(f"Параметр '{name}' має бути числом, отримано: {value!r}")
            if value < 0 or (name == "walking_speed_kmh" and value == 0):
                raise ValueError(f"Некоректне значення '{name}': {value}")
        if not isinstance(self.default_feed_path, str) or not self.default_feed_path.strip():
            raise ValueError("Параметр 'default_feed_path' має бути непорожнім рядком")
        known_levels = logging.getLevelNamesMapping()
        if not isinstance(self.log_level, str) or self.log_level.upper() not in known_levels:
            raise ValueError(f"Невідомий рівень логування: {self.log_level!r}")
        center = tuple(self.center) if isinstance(self.center, (list, tuple)) else ()
        if len(center) != 2 or not all(isinstance(c, (int, float)) and not isinstance(c, bool)
                                       for c in center):
            raise ValueError("Параметр 'center' має бути парою [широта, довгота], "
                             f"отримано: {self.center!r}")
        object.__setattr__(self, "center", (float(center[0]), float(center[1])))
        object.__setattr__(self, "log_level", self.log_level.upper())

    @classmethod
    def load(cls, path: str | Path = DEFAULT_CONFIG_PATH) -> "Settings":
        """
        Читає налаштування з JSON-файлу.

        Поведінка однакова для всіх проблемних випадків: відсутній файл, битий JSON
        чи не-словник дають значення за замовчуванням; невідомі ключі ігноруються;
        некоректне значення окремого параметра замінюється значенням за замовчуванням.
        Про кожну проблему пишеться попередження в лог.
        """
        path = Path(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            logger.warning("Файл конфігурації %s не знайдено, використовуються значення "
                           "за замовчуванням", path)
            return cls()
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.error("Не вдалося прочитати конфігурацію %s: %s. Використовуються значення "
                         "за замовчуванням", path, exc)
            return cls()
        if not isinstance(data, dict):
            logger.error("Конфігурація %s має бути JSON-об'єктом, використовуються значення "
                         "за замовчуванням", path)
            return cls()

        values: dict[str, Any] = {}
        for field in fields(cls):
            if field.name not in data:
                continue
            try:
                cls(**{field.name: data[field.name]})
            except (TypeError, ValueError) as exc:
                logger.warning("config.json: %s. Використовується значення за замовчуванням", exc)
                continue
            values[field.name] = data[field.name]
        return cls(**values)

    @property
    def feed_path(self) -> Path:
        """Абсолютний шлях до фіда за замовчуванням (відносний — від кореня репозиторію)."""
        path = Path(self.default_feed_path)
        return path if path.is_absolute() else ROOT / path

    def as_dict(self) -> dict[str, Any]:
        """Повертає налаштування як словник (для зворотної сумісності з load_config)."""
        return asdict(self)


def load_config(config_path: str | Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """
    Зворотна сумісність зі Спринтом 1: повертає словник налаштувань.

    На відміну від старої версії, відсутні ключі завжди доповнюються значеннями
    за замовчуванням, а битий JSON більше не дає порожнього словника.
    """
    return Settings.load(config_path).as_dict()
