"""Логер CityMove та його налаштування в точках запуску."""
import logging
from pathlib import Path


ROOT: Path = Path(__file__).resolve().parents[3]


DEFAULT_LOG_FILE: Path = ROOT / "citymove.log"


LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


logger = logging.getLogger("citymove")
logger.addHandler(logging.NullHandler())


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
