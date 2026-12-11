"""Підкоманди консольного інтерфейсу."""
import argparse
import sys
from dataclasses import replace

from ..core import Journey
from ..dataio import EXPORTERS
from ..domain import Network, NetworkError, ScheduleError, hhmm_to_minutes, minutes_to_hhmm
from ..infra import Settings, log_call, logger, timed
from ..service import CityMoveService


EXPECTED_ERRORS: tuple[type[BaseException], ...] = (NetworkError, OSError, ValueError)


def parse_time(value: str) -> float:
    """Адаптер спільного парсера часу HH:MM для argparse (дозволено й 25:10)."""
    try:
        return float(hhmm_to_minutes(value))
    except ScheduleError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


format_time = minutes_to_hhmm


def resolve_stop(network: Network, query: str) -> str:
    """Сумісний виклик пошуку зупинки за ID або назвою."""
    return CityMoveService(network, Settings()).find_stop(query)


def _settings(args: argparse.Namespace) -> Settings:
    return getattr(args, "settings", None) or Settings.load()


@timed(expected=EXPECTED_ERRORS)
@log_call(expected=EXPECTED_ERRORS)
def handle_route(args: argparse.Namespace) -> int:
    """Обробник ``route``: шукає найшвидший шлях і друкує його по ділянках."""
    settings = _settings(args)
    if not getattr(args, "walk", False):
        settings = replace(settings, max_walking_distance_m=0)
    service = CityMoveService.from_feed(args.feed, settings)
    start = service.find_stop(args.from_stop)
    end = service.find_stop(args.to_stop)
    logger.info("Пошук шляху: %s -> %s о %s", start, end, format_time(args.time))

    journey = service.journey(start, end, args.time, args.penalty)
    print_route_info(service.network, journey, args.time)
    return 0


@timed(expected=EXPECTED_ERRORS)
@log_call(expected=EXPECTED_ERRORS)
def handle_stats(args: argparse.Namespace) -> int:
    """Обробник ``stats``: перевіряє фід і друкує статистику та метрики мережі."""
    report = CityMoveService.validate(args.feed)
    for warning in report.warnings:
        print(f"Попередження: {warning}")
    if not report.is_valid:
        for error in report.errors:
            print(f"Помилка у фіді: {error}", file=sys.stderr)
        return 1

    service = CityMoveService.from_feed(args.feed, _settings(args))
    print_feed_stats(service.network, service.network_metrics(), args.top)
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

    network = CityMoveService.from_feed(args.feed, _settings(args)).network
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
    CityMoveService.from_feed(args.feed, _settings(args)).export(args.fmt, args.out)
    print(f"Мережу експортовано у формат '{args.fmt}': {args.out}")
    return 0


@log_call(expected=EXPECTED_ERRORS)
def handle_gui(args: argparse.Namespace) -> int:
    """Обробник ``gui``: завантажує фід і відкриває вікно tkinter."""
    try:
        from ..ui import run_gui  # tkinter потрібен лише для цієї команди
    except ImportError as exc:
        print(f"Помилка: для GUI потрібен tkinter ({exc}). "
              "Linux: sudo apt install python3-tk", file=sys.stderr)
        return 1

    settings = _settings(args)
    service = CityMoveService.from_feed(args.feed, settings)
    run_gui(service, settings)
    return 0


def print_route_info(network: Network, journey: Journey, time_0: float) -> None:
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
