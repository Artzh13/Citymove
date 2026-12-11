"""
Інфраструктура CityMove: налаштування (Settings), логування та декоратори.

Модуль не імпортує нічого з інших модулів проєкту, тому його можна
підключати звідусіль. Під час імпорту він НЕ налаштовує логування й не
створює файлів: це робить лише точка входу (CLI або GUI) викликом
``setup_logging(settings.log_level)``.

Рівні важливості повідомлень:
    DEBUG — подробиці для діагностики (влучання в кеш, початок виклику);
    INFO — штатна робота (час виконання команди, аргументи виклику);
    WARNING — очікувана помилка користувача (невідома зупинка, немає шляху);
    ERROR — неочікувана помилка, яку записуємо разом із traceback;
    CRITICAL — критичний збій програми.
"""

import json
import logging
import math
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, fields
from functools import wraps
from pathlib import Path
from typing import Any, Callable

ROOT: Path = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH: Path = ROOT / "config.json"
DEFAULT_LOG_FILE: Path = ROOT / "citymove.log"
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

# Логер проєкту. NullHandler: поки точка входу не викликала setup_logging(),
# повідомлення нікуди не виводяться і файл журналу не створюється.
logger = logging.getLogger("citymove")
logger.addHandler(logging.NullHandler())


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


def setup_logging(level: str | int = "INFO", log_file: str | Path | None = DEFAULT_LOG_FILE,
                  console_level: str | int = logging.WARNING) -> logging.Logger:
    """
    Налаштовує логер ``citymove``. Викликається лише з точок входу (CLI, GUI).

    У файл пишуться повідомлення від рівня ``level``, у консоль (stderr) — лише від
    ``console_level``, щоб журнал не змішувався з результатами команд. Повторний виклик
    замінює попередні обробники, а не дублює їх.

    :param level: рівень для файлу журналу (назва або число з модуля logging).
    :param log_file: шлях до файлу журналу; None — без файлу.
    :param console_level: рівень для виводу в консоль.
    :return: налаштований логер ``citymove``.
    :raises ValueError: якщо рівень невідомий.
    """
    file_level = logging.getLevelName(level.upper()) if isinstance(level, str) else level
    term_level = logging.getLevelName(console_level.upper()) if isinstance(console_level, str) \
        else console_level
    if not isinstance(file_level, int) or not isinstance(term_level, int):
        raise ValueError(f"Невідомий рівень логування: {level!r} / {console_level!r}")

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    formatter = logging.Formatter(LOG_FORMAT)
    console = logging.StreamHandler()
    console.setLevel(term_level)
    console.setFormatter(formatter)
    logger.addHandler(console)
    if log_file is not None:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(file_level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    logger.setLevel(min(file_level, term_level) if log_file is not None else term_level)
    logger.propagate = False
    return logger


def _decorator_with_options(decorator: Callable) -> Callable:
    """Дозволяє писати декоратор і як ``@name``, і як ``@name(параметри)``."""
    @wraps(decorator)
    def outer(func: Callable | None = None, **options: Any) -> Callable:
        if func is not None:
            return decorator(func, **options)
        return lambda f: decorator(f, **options)
    return outer


@_decorator_with_options
def timed(func: Callable, expected: tuple[type[BaseException], ...] = ()) -> Callable:
    """
    Декоратор: заміряє час виконання функції й записує його в лог.

    :param expected: винятки, що є очікуваними (напр. помилка користувача) — для них пишемо
                     WARNING, для решти — ERROR.
    """
    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        start = time.perf_counter()
        logger.debug("Початок виконання функції '%s'", func.__name__)
        try:
            result = func(*args, **kwargs)
        except Exception as exc:
            level = logging.WARNING if isinstance(exc, expected) else logging.ERROR
            logger.log(level, "Помилка у функції '%s' після %.4f с: %s",
                       func.__name__, time.perf_counter() - start, exc)
            raise
        logger.info("Функція '%s' виконана за %.4f с", func.__name__, time.perf_counter() - start)
        return result
    return wrapper


@_decorator_with_options
def log_call(func: Callable, expected: tuple[type[BaseException], ...] = ()) -> Callable:
    """
    Декоратор: записує в лог аргументи виклику, результат або виняток.

    :param expected: очікувані винятки (наприклад, NetworkError для опечатки в назві зупинки)
                     логуються як WARNING без traceback; неочікувані — як ERROR із traceback.
    """
    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        logger.info("Виклик '%s' з аргументами: args=%s, kwargs=%s", func.__name__, args, kwargs)
        try:
            result = func(*args, **kwargs)
        except Exception as exc:
            if isinstance(exc, expected):
                logger.warning("Очікувана помилка у '%s': %s", func.__name__, exc)
            else:
                logger.error("Виняток у функції '%s': %s", func.__name__, exc, exc_info=True)
            raise
        logger.info("Результат виконання '%s': %s", func.__name__, result)
        return result
    return wrapper


@_decorator_with_options
def memoize(func: Callable, maxsize: int | None = 256) -> Callable:
    """
    Декоратор: кешує результати функції (наприклад, знайдені шляхи) за аргументами виклику.

    Кеш обмежений ``maxsize`` записами (найдавніше використаний запис витісняється, LRU);
    ``maxsize=None`` — без обмеження. Виклик із нехешованими аргументами виконується без кешу.
    Винятки не кешуються. Доступні ``wrapper.cache_clear()`` і ``wrapper.cache_info()``.

    :raises ValueError: якщо maxsize не є додатним цілим числом або None.
    """
    if maxsize is not None and (not isinstance(maxsize, int) or maxsize <= 0):
        raise ValueError(f"maxsize має бути додатним цілим або None, отримано: {maxsize!r}")
    cache: OrderedDict[Any, Any] = OrderedDict()
    stats = {"hits": 0, "misses": 0}

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        key = (args, tuple(sorted(kwargs.items())))
        try:
            hit = key in cache
        except TypeError:  # нехешовані аргументи (список, словник) — просто виконуємо функцію
            return func(*args, **kwargs)
        if hit:
            stats["hits"] += 1
            cache.move_to_end(key)
            logger.debug("Використано закешований результат для '%s' з аргументами: %s",
                         func.__name__, key)
            return cache[key]
        stats["misses"] += 1
        result = func(*args, **kwargs)
        cache[key] = result
        if maxsize is not None and len(cache) > maxsize:
            cache.popitem(last=False)
        return result

    def cache_clear() -> None:
        """Очищає кеш і лічильники."""
        cache.clear()
        stats["hits"] = stats["misses"] = 0

    def cache_info() -> dict[str, int | None]:
        """Повертає кількість влучань, промахів, поточний і максимальний розмір кешу."""
        return {"hits": stats["hits"], "misses": stats["misses"],
                "size": len(cache), "maxsize": maxsize}

    wrapper.cache_clear = cache_clear
    wrapper.cache_info = cache_info
    return wrapper
