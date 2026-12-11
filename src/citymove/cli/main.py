"""Точка входу й парсер консольного інтерфейсу."""
import argparse
import sys

from ..infra import Settings, setup_logging
from .commands import COMMANDS, EXPECTED_ERRORS


def create_parser(settings: Settings | None = None) -> argparse.ArgumentParser:
    """Створює парсер: по одній підкоманді на кожну команду з ``COMMANDS``."""
    settings = settings or Settings.load()
    parser = argparse.ArgumentParser(prog="citymove",
                                     description="СИМУЛЯТОР МІСЬКОЇ ТРАНСПОРТНОЇ МЕРЕЖІ")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for cmd in COMMANDS:
        sub = subparsers.add_parser(cmd.name, help=cmd.help)
        cmd.add_arguments(sub, settings)
        sub.add_argument("--feed", default=settings.default_feed_path,
                         help="папка або .zip з GTFS-фідом "
                              f"(за замовчуванням {settings.default_feed_path})")
        sub.set_defaults(handler=cmd, settings=settings)
    return parser


def main(argv: list[str] | None = None, *, settings: Settings | None = None,
         configure_logging: bool = False) -> int:
    """
    Точка входу CLI; повертає код завершення.

    0 — успіх, 1 — помилка в даних (невідома зупинка, немає шляху, битий фід),
    2 — неправильні аргументи (argparse завершує програму через SystemExit).

    :param configure_logging: True лише під час запуску з командного рядка — тоді
                              налаштовується журнал ``citymove.log``.
    """
    settings = settings or Settings.load()
    if configure_logging:
        setup_logging(settings.log_level)
    args = create_parser(settings).parse_args(argv)
    try:
        return args.handler.run(args)
    except EXPECTED_ERRORS as exc:
        print(f"Помилка: {exc}", file=sys.stderr)
        return 1
