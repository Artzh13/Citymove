"""
Консольний інтерфейс CityMove (argparse) на патерні Command.

Кожна підкоманда — окремий клас ``Command`` зі списку ``COMMANDS``; щоб додати нову,
досить дописати клас і внести його в список, ``create_parser`` змінювати не треба.

Запуск із кореня репозиторію:
    python -m src.citymove.cli route --from "Вокзал" --to "Парк" --time 07:55 [--walk]
    python -m src.citymove.cli stats [--feed data/gtfs_static]
    python -m src.citymove.cli draw --out map.png
    python -m src.citymove.cli export --fmt json --out network.json
    python -m src.citymove.cli gui
"""

import argparse
import sys

from .core import TransportRouter, find_journey
from .dataio import EXPORTERS, export_network, load_network, validate_feed
from .domain import (Network, NetworkError, ScheduleError, StopNotFoundError, hhmm_to_minutes,
                     minutes_to_hhmm)
from .infra import Settings, log_call, logger, setup_logging, timed

# Налаштування читаються один раз; argparse бере з них значення за замовчуванням.
SETTINGS = Settings.load()
CONFIG = SETTINGS.as_dict()  # зворотна сумісність зі Спринтом 1
DEFAULT_FEED = SETTINGS.default_feed_path
DEFAULT_PENALTY = float(SETTINGS.transfer_penalty_min)

# Помилки користувача/даних: логуються як WARNING без traceback і дають код виходу 1.
EXPECTED_ERRORS: tuple[type[BaseException], ...] = (NetworkError, OSError, ValueError)


def parse_time(value: str) -> float:
    """Адаптер спільного парсера часу HH:MM для argparse (дозволено й 25:10)."""
    try:
        return float(hhmm_to_minutes(value))
    except ScheduleError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


format_time = minutes_to_hhmm


def resolve_stop(network: Network, query: str) -> str:
    """
    Шукає зупинку за stop_id або назвою (без урахування регістру) і повертає stop_id.

    :raises StopNotFoundError: якщо зупинку не знайдено.
    """
    if query in network.stops:
        return query
    matches = [s.stop_id for s in network.stops.values() if s.name.lower() == query.lower()]
    if not matches:
        raise StopNotFoundError(query)
    if len(matches) > 1:
        logger.warning("Назві '%s' відповідає %d зупинок, обрано %s: %s",
                       query, len(matches), matches[0], matches)
    return matches[0]


# ─────────────────────────── обробники команд ───────────────────────────

@timed(expected=EXPECTED_ERRORS)
@log_call(expected=EXPECTED_ERRORS)
def handle_route(args: argparse.Namespace) -> int:
    """Обробник ``route``: шукає найшвидший шлях і друкує його по ділянках."""
    network = load_network(args.feed)
    start = resolve_stop(network, args.from_stop)
    end = resolve_stop(network, args.to_stop)
    logger.info("Пошук шляху: %s -> %s о %s", start, end, format_time(args.time))

    settings = getattr(args, "settings", SETTINGS)
    walk = {}
    if getattr(args, "walk", False):
        walk = {"max_walk_m": float(settings.max_walking_distance_m),
                "walk_kmh": float(settings.walking_speed_kmh)}
    journey = find_journey(network, start, end, args.time, args.penalty, **walk)
    print_route_info(network, journey, args.time)
    return 0


@timed(expected=EXPECTED_ERRORS)
@log_call(expected=EXPECTED_ERRORS)
def handle_stats(args: argparse.Namespace) -> int:
    """Обробник ``stats``: перевіряє фід і друкує статистику та метрики мережі."""
    report = validate_feed(args.feed)
    for warning in report.warnings:
        print(f"Попередження: {warning}")
    if not report.is_valid:
        for error in report.errors:
            print(f"Помилка у фіді: {error}", file=sys.stderr)
        return 1

    network = load_network(args.feed)
    metrics = TransportRouter(network).network_metrics()
    print_feed_stats(network, metrics, args.top)
    return 0


def _route_patterns(network: Network) -> list[tuple[str, list[str]]]:
    """Унікальні послідовності зупинок кожного маршруту (обидва напрямки рейсів)."""
    patterns: dict[str, set[tuple[str, ...]]] = {}
    for trip in network.trips.values():
        stops = tuple(stop_id for stop_id, _, _ in trip.stop_times)
        if len(stops) >= 2:
            patterns.setdefault(trip.route.route_id, set()).add(stops)
    result = []
    for route in network.routes.values():
        for pattern in patterns.get(route.route_id, {tuple(route.stops)}):
            result.append((route.transport.name(), list(pattern)))
    return result


@timed(expected=EXPECTED_ERRORS)
@log_call(expected=EXPECTED_ERRORS)
def handle_draw(args: argparse.Namespace) -> int:
    """Обробник ``draw``: малює зупинки й лінії маршрутів (обидва напрямки) у файл."""
    import matplotlib
    matplotlib.use("Agg")  # без вікна: працює і в консолі, і в тестах
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    network = load_network(args.feed)
    colors = {"Автобус": "#2563eb", "Трамвай": "#ea580c",
              "Тролейбус": "#059669", "Метро": "#e11d48"}
    fig, ax = plt.subplots(figsize=(10, 10))
    lines, line_colors = [], []
    for kind, stop_ids in _route_patterns(network):
        points = [(network.stops[s].lon, network.stops[s].lat)
                  for s in stop_ids if s in network.stops]
        if len(points) >= 2:
            lines.append(points)
            line_colors.append(colors.get(kind, "#64748b"))
    ax.add_collection(LineCollection(lines, colors=line_colors, linewidths=0.7, alpha=0.6))
    ax.scatter([s.lon for s in network], [s.lat for s in network], s=4, color="black", zorder=3)
    ax.autoscale()
    ax.set_title(f"Мережа: {len(network.stops)} зупинок, {len(network.routes)} маршрутів")
    ax.set_xlabel("Довгота, °")
    ax.set_ylabel("Широта, °")
    fig.savefig(args.out, dpi=150, bbox_inches="tight")
    plt.close(fig)

    print(f"Карту мережі збережено у файл: {args.out}")
    return 0


@timed(expected=EXPECTED_ERRORS)
@log_call(expected=EXPECTED_ERRORS)
def handle_export(args: argparse.Namespace) -> int:
    """Обробник ``export``: зберігає мережу у JSON (файл) або CSV (папка GTFS)."""
    network = load_network(args.feed)
    export_network(network, args.fmt, args.out)
    print(f"Мережу експортовано у формат '{args.fmt}': {args.out}")
    return 0


@log_call(expected=EXPECTED_ERRORS)
def handle_gui(args: argparse.Namespace) -> int:
    """Обробник ``gui``: завантажує фід і відкриває вікно tkinter."""
    try:
        from .ui import run_gui  # tkinter потрібен лише для цієї команди
    except ImportError as exc:
        print(f"Помилка: для GUI потрібен tkinter ({exc}). "
              "Linux: sudo apt install python3-tk", file=sys.stderr)
        return 1

    network = load_network(args.feed)
    run_gui(network, getattr(args, "settings", SETTINGS))
    return 0


def print_route_info(network: Network, journey, time_0: float) -> None:
    """Виводить знайдений маршрут по ділянках, час у дорозі та кількість пересадок."""
    print("\n--- ЗНАЙДЕНИЙ МАРШРУТ ---")
    for step, (trip_id, frm, to, dep, arr) in enumerate(journey.legs, start=1):
        title = "Пішки"
        if trip_id is not None:
            route = network.trips[trip_id].route
            title = f"{route.transport.name()} №{route.short_name}"
        print(f"  {step}. {title}: "
              f"{network.stops[frm].name} ({format_time(dep)}) -> "
              f"{network.stops[to].name} ({format_time(arr)})")
    print(f"Відправлення:    {format_time(time_0)}")
    print(f"Прибуття:        {format_time(journey.arrival)}")
    print(f"Час у дорозі:    {journey.arrival - time_0:.0f} хв")
    print(f"Пересадок:       {journey.transfers}")
    print("-------------------------\n")


def print_feed_stats(network: Network, metrics: dict, top: int = 5) -> None:
    """Виводить статистику GTFS та метрики мережі."""
    print("\n=== СТАТИСТИКА МЕРЕЖІ ===")
    print(f"Часова зона:      {network.timezone}")
    print(f"Усього зупинок:   {len(network.stops)}")
    print(f"Усього маршрутів: {len(network.routes)}")
    print(f"Усього рейсів:    {len(network.trips)}")
    print(f"Діаметр мережі:   {metrics['diameter']}")
    print(f"Сер. довжина шляху: {metrics['average_path_length']:.2f} перегонів")
    centrality = sorted(metrics["degree_centrality"].items(), key=lambda kv: kv[1], reverse=True)
    print(f"Топ-{top} зупинок за зв'язністю:")
    for stop_id, value in centrality[:top]:
        print(f"  {network.stops[stop_id].name:<35} {value:.4f}")
    print("=========================\n")


# ─────────────────────────── патерн Command ───────────────────────────

class Command:
    """
    Базова команда CLI.

    Нащадок задає ``name`` і ``help``, додає власні аргументи в ``add_arguments``
    і виконує дію в ``run``, повертаючи код завершення.
    """

    name: str = ""
    help: str = ""

    def add_arguments(self, parser: argparse.ArgumentParser, settings: Settings) -> None:
        """Додає аргументи підкоманди (за замовчуванням — жодних)."""

    def run(self, args: argparse.Namespace) -> int:
        """Виконує команду; повертає 0 при успіху."""
        raise NotImplementedError


class RouteCommand(Command):
    """``route``: найшвидший шлях між двома зупинками з урахуванням пересадок."""

    name = "route"
    help = "знайти найшвидший маршрут"

    def add_arguments(self, parser: argparse.ArgumentParser, settings: Settings) -> None:
        parser.add_argument("--from", dest="from_stop", required=True,
                            help="початкова зупинка (stop_id або назва)")
        parser.add_argument("--to", dest="to_stop", required=True,
                            help="кінцева зупинка (stop_id або назва)")
        parser.add_argument("--time", required=True, type=parse_time,
                            help="час відправлення у форматі HH:MM")
        parser.add_argument("--penalty", type=float, default=float(settings.transfer_penalty_min),
                            help="штраф за пересадку у хвилинах "
                                 f"(за замовчуванням {float(settings.transfer_penalty_min)})")
        parser.add_argument("--walk", action="store_true",
                            help="дозволити пішохідні переходи "
                                 "(відстань і швидкість — з config.json)")

    def run(self, args: argparse.Namespace) -> int:
        return handle_route(args)


class StatsCommand(Command):
    """``stats``: перевірка фіда, статистика й метрики мережі."""

    name = "stats"
    help = "показати статистику та звіт про GTFS-фід"

    def add_arguments(self, parser: argparse.ArgumentParser, settings: Settings) -> None:
        parser.add_argument("--top", type=_positive_int, default=5,
                            help="скільки найзв'язніших зупинок показати")

    def run(self, args: argparse.Namespace) -> int:
        return handle_stats(args)


class DrawCommand(Command):
    """``draw``: карта мережі у графічний файл."""

    name = "draw"
    help = "зберегти графічний файл із картою мережі"

    def add_arguments(self, parser: argparse.ArgumentParser, settings: Settings) -> None:
        parser.add_argument("--out", required=True, help="шлях для збереження зображення")

    def run(self, args: argparse.Namespace) -> int:
        return handle_draw(args)


class ExportCommand(Command):
    """``export``: експорт мережі у JSON або CSV (GTFS)."""

    name = "export"
    help = "експортувати мережу у JSON або CSV"

    def add_arguments(self, parser: argparse.ArgumentParser, settings: Settings) -> None:
        parser.add_argument("--fmt", required=True, choices=sorted(EXPORTERS),
                            help="формат експорту (json або csv)")
        parser.add_argument("--out", required=True,
                            help="шлях до файлу (json) або папки (csv) для експорту")

    def run(self, args: argparse.Namespace) -> int:
        return handle_export(args)


class GuiCommand(Command):
    """``gui``: графічний інтерфейс tkinter для того самого фіда."""

    name = "gui"
    help = "відкрити графічний інтерфейс (карта, маршрут кліком, анімація)"

    def run(self, args: argparse.Namespace) -> int:
        return handle_gui(args)


def _positive_int(value: str) -> int:
    """Тип argparse: ціле число > 0."""
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"очікується ціле число, отримано: {value!r}") from None
    if number <= 0:
        raise argparse.ArgumentTypeError(f"значення має бути більшим за 0, отримано: {number}")
    return number


COMMANDS: list[Command] = [
    RouteCommand(), StatsCommand(), DrawCommand(), ExportCommand(), GuiCommand(),
]
HANDLERS = {cmd.name: cmd.run for cmd in COMMANDS}  # зворотна сумісність зі Спринтом 1


def create_parser(settings: Settings | None = None) -> argparse.ArgumentParser:
    """Створює парсер: по одній підкоманді на кожну команду з ``COMMANDS``."""
    settings = settings or SETTINGS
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
    settings = settings or SETTINGS
    if configure_logging:
        setup_logging(settings.log_level)
    args = create_parser(settings).parse_args(argv)
    try:
        return args.handler.run(args)
    except EXPECTED_ERRORS as exc:
        print(f"Помилка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(configure_logging=True))
