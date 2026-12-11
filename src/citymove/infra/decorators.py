"""Декоратори логування, вимірювання часу й кешування."""
import logging
import time
from collections import OrderedDict
from functools import wraps
from typing import Any, Callable

from .log import logger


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
