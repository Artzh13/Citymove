"""Завантаження GTFS-таблиць та побудова доменної мережі Network (роль B)."""

from pathlib import Path
from typing import Iterable

from ..domain import Network, Route, ScheduleError, ServiceCalendar, Stop, TransportFactory, TransportUnit, Trip
from .cache import (
    DEFAULT_CACHE_FILENAME, is_cache_valid, load_network_cache, network_cache_path,
    save_network_cache,
)
from .feed import GtfsFeed, open_feed
from .readers import StopTimeRow, WEEKDAY_COLUMNS, iter_stop_times, parse_agency_timezone
from .validation import validate_feed

StopTimes = list[tuple[str, int, int]]


def make_transport(route_type: str) -> TransportUnit:
    """
    Повертає транспортну одиницю за GTFS-кодом route_type з routes.txt (через TransportFactory).
    У київських даних: 0 — трамвай, 1 — метро, 3 — автобус, 11 — тролейбус.

    :param route_type: тип маршруту з routes.txt
    :return: спільний екземпляр TransportUnit (невідомі типи вважаються автобусом)
    """
    return TransportFactory.from_gtfs(route_type)


def fix_midnight(schedule: StopTimes) -> StopTimes:
    """
    Робить розклад рейсу неспадним за часом.
    Деякі фіди (зокрема київський) пишуть час після опівночі як «00:05» замість «24:05».
    Якщо час «стрибає назад», до нього та всіх наступних часів додається доба (1440 хв).

    :param schedule: розклад рейсу [(stop_id, arrival_min, departure_min), ...]
    :return: виправлений розклад у тому ж форматі
    """
    result = []
    shift = 0
    last_time = 0

    for stop_id, arrival, departure in schedule:
        if arrival + shift < last_time:
            shift += 24 * 60
        last_time = departure + shift
        result.append((stop_id, arrival + shift, departure + shift))

    return result


def group_stop_times(records: Iterable[StopTimeRow]) -> dict[str, StopTimes]:
    """
    Групує записи stop_times за рейсами, сортує за stop_sequence та виправляє перехід через опівніч.

    :param records: результат iter_stop_times() або GtfsFeed.iter_stop_times()
    :return: словник {trip_id: [(stop_id, arrival_min, departure_min), ...]}
    """
    rows_by_trip: dict[str, list[tuple[int, str, int, int]]] = {}

    for trip_id, seq, stop_id, arrival, departure in records:
        rows_by_trip.setdefault(trip_id, []).append((seq, stop_id, arrival, departure))

    stop_times: dict[str, StopTimes] = {}
    for trip_id, rows in rows_by_trip.items():
        rows.sort()
        schedule = [(stop_id, arrival, departure) for _seq, stop_id, arrival, departure in rows]
        stop_times[trip_id] = fix_midnight(schedule)

    return stop_times


def load_stop_times(path: str | Path) -> dict[str, StopTimes]:
    """
    Завантажує stop_times.txt через потоковий генератор і групує його за рейсами.

    :param path: шлях до stop_times.txt
    :return: словник {trip_id: [(stop_id, arrival_min, departure_min), ...]}
    """
    return group_stop_times(iter_stop_times(path))


def load_stops(feed: GtfsFeed) -> dict[str, Stop]:
    """
    Завантажує зупинки зі stops.txt.

    :param feed: відкритий GtfsFeed
    :return: словник {stop_id: Stop}
    """
    stops: dict[str, Stop] = {}
    for row in feed.rows("stops.txt"):
        stop_id = row["stop_id"]
        lat = float(row["stop_lat"])
        lon = float(row["stop_lon"])
        stops[stop_id] = Stop(stop_id, row["stop_name"], lat, lon)
    return stops


def load_routes(
    feed: GtfsFeed,
    trip_rows: list[dict[str, str]],
    stop_times: dict[str, StopTimes],
) -> dict[str, Route]:
    """
    Завантажує маршрути з routes.txt.
    Список зупинок маршруту береться з його найдовшого рейсу (без повторів).

    :param feed: відкритий GtfsFeed
    :param trip_rows: рядки з trips.txt (лише рейси, для яких є розклад)
    :param stop_times: результат group_stop_times()
    :return: словник {route_id: Route}
    """
    longest_trip: dict[str, str] = {}
    for row in trip_rows:
        route_id, trip_id = row["route_id"], row["trip_id"]
        best = longest_trip.get(route_id)
        if best is None or len(stop_times[trip_id]) > len(stop_times[best]):
            longest_trip[route_id] = trip_id

    routes: dict[str, Route] = {}
    for row in feed.rows("routes.txt"):
        route_id = row["route_id"]
        schedule = stop_times.get(longest_trip.get(route_id, ""), [])
        stops = list(dict.fromkeys(stop_id for stop_id, _arr, _dep in schedule))
        transport = make_transport(row["route_type"])
        routes[route_id] = Route(route_id, row["route_short_name"], transport, stops)

    return routes


def load_trips(
    trip_rows: list[dict[str, str]],
    routes: dict[str, Route],
    stop_times: dict[str, StopTimes],
) -> dict[str, Trip]:
    """
    Створює рейси. start_time — час відправлення з першої зупинки (хв від опівночі).
    Рейси, маршруту яких немає в routes, пропускаються.

    :param trip_rows: рядки з trips.txt (лише рейси, для яких є розклад)
    :param routes: результат load_routes()
    :param stop_times: результат group_stop_times()
    :return: словник {trip_id: Trip}
    """
    trips: dict[str, Trip] = {}
    for row in trip_rows:
        route = routes.get(row["route_id"])
        if route is None:
            continue

        trip_id = row["trip_id"]
        schedule = stop_times[trip_id]
        start_time = schedule[0][2]
        direction_id = int((row.get("direction_id") or "").strip() == "1")
        trips[trip_id] = Trip(trip_id, route, start_time, row["service_id"], schedule, direction_id)

    return trips


def load_calendar(feed: GtfsFeed) -> ServiceCalendar:
    """
    Перетворює calendar.txt на ServiceCalendar {service_id: {дні тижня 0..6}}.
    Фід без calendar.txt дає порожній календар — тоді всі рейси вважаються щоденними.

    :param feed: відкритий GtfsFeed
    :return: ServiceCalendar
    :raises ScheduleError: якщо в calendar.txt немає service_id або колонки якогось дня тижня
    """
    if not feed.has("calendar.txt"):
        return ServiceCalendar()

    missing = {"service_id", *WEEKDAY_COLUMNS} - set(feed.header("calendar.txt"))
    if missing:
        raise ScheduleError(f"У calendar.txt відсутні обов'язкові колонки: {sorted(missing)}")

    days = {}
    for row in feed.rows("calendar.txt"):
        days[row["service_id"]] = {i for i, day in enumerate(WEEKDAY_COLUMNS) if row[day].strip() == "1"}
    return ServiceCalendar(days)


def build_network(
    stops: dict[str, Stop],
    routes: dict[str, Route],
    trips: dict[str, Trip],
    transfer_time: int = 5,
) -> Network:
    """
    Збирає мережу через інваріантні методи агрегата Network (add_node, add_route, add_trip).

    :param stops: результат load_stops()
    :param routes: результат load_routes()
    :param trips: результат load_trips()
    :param transfer_time: час на пересадку у хвилинах
    :return: зібраний об'єкт Network із побудованими відсортованими ребрами
    """
    network = Network(transfer_time)
    for stop in stops.values():
        network.add_node(stop)
    for route in routes.values():
        network.add_route(route)
    for trip in trips.values():
        network.add_trip(trip)
    return network


def load_network(
    source: str | Path | GtfsFeed,
    transfer_time: int = 5,
    strict_validation: bool = False,
    use_cache: bool = False,
    cache_filename: str = DEFAULT_CACHE_FILENAME,
    cache_dir: str | Path | None = None,
) -> Network:
    """
    Завантажує GTFS-фід, валідує його, визначає часову зону, календар і будує мережу.
    Фід відкривається один раз і для валідації, і для побудови мережі.
    Кеш фіда-папки зберігається у data/cache/ або явно заданій cache_dir.

    :param source: шлях до папки чи .zip з GTFS або вже відкритий GtfsFeed
    :param transfer_time: час на пересадку у хвилинах
    :param strict_validation: якщо True, валідатор викидає винятки при критичних помилках
    :param use_cache: якщо True, використовує версіонований кеш за його наявності та свіжості
    :param cache_filename: ім'я файлу кешу
    :param cache_dir: окрема директорія для файлу кешу (за замовчуванням data/cache/)
    :return: готовий Network із полями timezone та calendar
    :raises ScheduleError: якщо фіда за шляхом немає або zip пошкоджено
    """
    folder = source.path if isinstance(source, GtfsFeed) else Path(source)
    cache_path = (network_cache_path(folder, cache_filename, cache_dir)
                  if use_cache and folder.is_dir() and not strict_validation else None)

    if cache_path is not None and is_cache_valid(folder, cache_path):
        try:
            cached = load_network_cache(cache_path, source=folder)
            if cached.transfer_time == transfer_time:
                return cached
        except Exception:
            # Якщо кеш застарів або пошкоджений, відновлюємо мережу з CSV
            pass

    with open_feed(source) as feed:
        validate_feed(feed, strict=strict_validation)

        stops = load_stops(feed)
        stop_times = group_stop_times(feed.iter_stop_times())
        trip_rows = [row for row in feed.rows("trips.txt") if row["trip_id"] in stop_times]

        routes = load_routes(feed, trip_rows, stop_times)
        trips = load_trips(trip_rows, routes, stop_times)
        network = build_network(stops, routes, trips, transfer_time)

        network.timezone = (
            parse_agency_timezone(feed.rows("agency.txt"))
            if feed.has("agency.txt")
            else "UTC"
        )
        network.calendar = load_calendar(feed)

    if cache_path is not None:
        try:
            save_network_cache(network, cache_path, source=folder)
        except Exception:
            pass

    return network
