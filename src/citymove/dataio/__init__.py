import csv
import io
import pickle
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, Iterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..domain import (
    Bus, Metro, Network, Route, ScheduleError, ServiceCalendar, Stop, Tram, TransportUnit, Trip,
    Trolleybus, StopNotFoundError, RouteNotFoundError,
)

Schedule = list[tuple[str, int, int]]

TRANSPORT_BY_ROUTE_TYPE: dict[str, type[TransportUnit]] = {
    '0': Tram,
    '1': Metro,
    '3': Bus,
    '11': Trolleybus,
}


def read_csv(path: str | Path) -> Iterator[dict[str, str]]:
    """
    Построчно читає GTFS csv-файл.
    :param path: шлях до файлу
    :return: генератор рядків у вигляді словників {назва_колонки: значення}
    """
    with open(path, mode='r', encoding='utf-8-sig', newline='') as file:
        yield from csv.DictReader(file)


class GtfsFeed:
    """
    Єдиний інтерфейс читання GTFS-фіда з папки або з .zip без розпакування (Adapter).
    Zip відкривається в __enter__ і закривається в __exit__ (Context Manager):

        with GtfsFeed('data/gtfs_kyiv.zip') as feed:
            for row in feed.rows('stops.txt'): ...

    Папку можна читати й без with.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._zip: zipfile.ZipFile | None = None
        self._members: dict[str, str] = {}

    def __enter__(self) -> 'GtfsFeed':
        if not self.path.exists():
            raise ScheduleError(f"Фід не знайдено: {self.path}")
        if self.is_zip:
            try:
                self._zip = zipfile.ZipFile(self.path)
            except zipfile.BadZipFile:
                raise ScheduleError(f"Пошкоджений zip-архів фіда: {self.path}") from None
            # деякі фіди пакують файли в підпапку архіву, тому шукаємо за кінцем імені
            for member in self._zip.namelist():
                if not member.endswith('/') and not member.startswith('__MACOSX'):
                    self._members.setdefault(member.rsplit('/', 1)[-1], member)
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if self._zip:
            self._zip.close()
            self._zip = None
            self._members = {}
        # False — виняток з тіла with не «ковтаємо»
        return False

    @property
    def is_zip(self) -> bool:
        """True, якщо фід — zip-архів."""
        return self.path.suffix.lower() == '.zip'

    def _require_open(self) -> None:
        # у неіснуючому фіді просто немає файлів, а наявний zip читається лише всередині with
        if self.is_zip and self._zip is None and self.path.exists():
            raise ScheduleError(f"Zip-фід {self.path.name} треба відкрити через 'with GtfsFeed(...)'")

    def has(self, name: str) -> bool:
        """Перевіряє, чи є у фіді файл name (напр. 'calendar.txt')."""
        self._require_open()
        if self._zip:
            return name in self._members
        return (self.path / name).is_file()

    def open(self, name: str) -> io.TextIOBase:
        """Відкриває файл фіда як текстовий потік (BOM у UTF-8 відкидається)."""
        self._require_open()
        if self._zip:
            if name not in self._members:
                raise ScheduleError(f"Файл {name} відсутній в архіві {self.path.name}")
            return io.TextIOWrapper(self._zip.open(self._members[name]), encoding='utf-8-sig', newline='')
        return open(self.path / name, encoding='utf-8-sig', newline='')

    def header(self, name: str) -> list[str]:
        """Повертає назви колонок файлу (порожній список для порожнього файлу)."""
        with self.open(name) as file:
            return csv.DictReader(file).fieldnames or []

    def rows(self, name: str) -> Iterator[dict[str, str]]:
        """Построчно віддає рядки файлу у вигляді словників {колонка: значення}."""
        with self.open(name) as file:
            yield from csv.DictReader(file)

    def iter_stop_times(self) -> Iterator['StopTimeRecord']:
        """Потоково читає stop_times.txt фіда, як і iter_stop_times(path)."""
        return parse_stop_times(self.rows('stop_times.txt'), f"{self.path.name}/stop_times.txt")

    def __repr__(self) -> str:
        return f"GtfsFeed({str(self.path)!r})"


@contextmanager
def open_feed(source: 'str | Path | GtfsFeed') -> Iterator[GtfsFeed]:
    """
    Дає відкритий GtfsFeed для шляху до папки, шляху до zip або вже відкритого фіда.
    Чужий GtfsFeed не закриваємо — ним керує той, хто його відкрив.
    """
    if isinstance(source, GtfsFeed):
        yield source
    else:
        with GtfsFeed(source) as feed:
            yield feed


def time_to_minutes(time_str: str) -> int:
    """
    Перетворює GTFS-час «HH:MM:SS» на хвилини від опівночі.
    Години можуть бути більшими за 24 (рейси після опівночі, напр. «25:10:00» -> 1510).
    :param time_str: час у форматі «HH:MM:SS»
    :return: кількість хвилин від опівночі (секунди відкидаються)
    :raises ScheduleError: якщо формат часу некоректний
    """
    try:
        hours, minutes, _seconds = map(int, time_str.strip().split(':'))
    except ValueError:
        raise ScheduleError(f"Некоректний час у розкладі: '{time_str}'") from None
    return hours * 60 + minutes


def make_transport(route_type: str) -> TransportUnit:
    """
    Створює об'єкт транспорту за значенням route_type з routes.txt.
    У київських даних: 0 — трамвай, 1 — метро, 3 — автобус, 11 — тролейбус.
    :param route_type: тип маршруту з routes.txt
    :return: об'єкт відповідного класу TransportUnit (невідомі типи вважаються автобусом)
    """
    transport_class = TRANSPORT_BY_ROUTE_TYPE.get(route_type, Bus)
    return transport_class()


def fix_midnight(schedule: Schedule) -> Schedule:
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


def load_stops(feed: GtfsFeed) -> dict[str, Stop]:
    """
    Завантажує зупинки зі stops.txt.
    :param feed: відкритий GtfsFeed
    :return: словник {stop_id: Stop}
    """
    stops = {}
    for row in feed.rows('stops.txt'):
        stop_id = row['stop_id']
        lat = float(row['stop_lat'])
        lon = float(row['stop_lon'])
        stops[stop_id] = Stop(stop_id, row['stop_name'], lat, lon)
    return stops


def load_routes(feed: GtfsFeed, trip_rows: list[dict[str, str]],
                stop_times: dict[str, Schedule]) -> dict[str, Route]:
    """
    Завантажує маршрути з routes.txt.
    Список зупинок маршруту береться з його найдовшого рейсу (без повторів).
    :param feed: відкритий GtfsFeed
    :param trip_rows: рядки з trips.txt (лише рейси, для яких є розклад)
    :param stop_times: результат load_stop_times()
    :return: словник {route_id: Route}
    """
    longest_trip: dict[str, str] = {}
    for row in trip_rows:
        route_id, trip_id = row['route_id'], row['trip_id']
        best = longest_trip.get(route_id)
        if best is None or len(stop_times[trip_id]) > len(stop_times[best]):
            longest_trip[route_id] = trip_id

    routes = {}
    for row in feed.rows('routes.txt'):
        route_id = row['route_id']

        schedule = stop_times.get(longest_trip.get(route_id), [])
        stops = list(dict.fromkeys(stop_id for stop_id, _arr, _dep in schedule))

        transport = make_transport(row['route_type'])
        routes[route_id] = Route(route_id, row['route_short_name'], transport, stops)

    return routes


def load_trips(trip_rows: list[dict[str, str]], routes: dict[str, Route],
               stop_times: dict[str, Schedule]) -> dict[str, Trip]:
    """
    Створює рейси. start_time — час відправлення з першої зупинки (хв від опівночі).
    Рейси, маршруту яких немає в routes, пропускаються.
    :param trip_rows: рядки з trips.txt (лише рейси, для яких є розклад)
    :param routes: результат load_routes()
    :param stop_times: результат load_stop_times()
    :return: словник {trip_id: Trip}
    """
    trips = {}
    for row in trip_rows:
        route = routes.get(row['route_id'])
        if route is None:
            continue

        trip_id = row['trip_id']
        schedule = stop_times[trip_id]
        start_time = schedule[0][2]
        direction_id = int((row.get('direction_id') or '').strip() == '1')
        trips[trip_id] = Trip(trip_id, route, start_time, row['service_id'], schedule, direction_id)

    return trips


def build_network(stops: dict[str, Stop], routes: dict[str, Route],
                  trips: dict[str, Trip], transfer_time: int = 5) -> Network:
    """
    Збирає мережу та будує ребра графа між сусідніми зупинками кожного рейсу.
    :param stops: результат load_stops()
    :param routes: результат load_routes()
    :param trips: результат load_trips()
    :param transfer_time: час на пересадку у хвилинах
    :return: Network, де edges =
             {from_stop_id: [(to_stop_id, departure_min, travel_min, trip_id), ...]},
             кожен список ребер відсортовано за часом відправлення
    """
    network = Network(transfer_time)
    network.stops = stops
    network.routes = routes
    network.trips = trips

    for trip in trips.values():
        schedule = trip.stop_times
        for current, following in zip(schedule, schedule[1:]):
            from_stop, _, departure = current
            to_stop, arrival, _ = following
            edge = (to_stop, departure, arrival - departure, trip.trip_id)
            network.edges.setdefault(from_stop, []).append(edge)

    for edges in network.edges.values():
        edges.sort(key=lambda edge: edge[1])

    return network



class FeedValidationReport:
    """
    Звіт за результатами валідації GTFS-фіда.

    Атрибути:
        errors (list[str]): Список критичних помилок цілісності або структури.
        warnings (list[str]): Список некритичних зауважень (напр. порожні необов'язкові поля).
        stats (dict[str, int]): Лічильники перевірених сутностей фіда.
    """

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.stats: dict[str, int] = {
            'stops_count': 0,
            'routes_count': 0,
            'trips_count': 0,
            'stop_times_count': 0,
        }

    @property
    def is_valid(self) -> bool:
        """Повертає True, якщо немає критичних помилок у фіді."""
        return len(self.errors) == 0

    def add_error(self, message: str) -> None:
        """Додає повідомлення про помилку у звіт."""
        self.errors.append(message)

    def add_warning(self, message: str) -> None:
        """Додає повідомлення про попередження у звіт."""
        self.warnings.append(message)

    def format_summary(self) -> str:
        """
        Формує читабельний текстовий підсумок звіту валідації.
        :return: відформатований рядок підсумкового звіту
        """
        status_label = "ВАЛІДНИЙ (OK)" if self.is_valid else "НЕВАЛІДНИЙ (FAIL)"
        lines = [
            "=" * 60,
            f"ЗВІТ ВАЛІДАЦІЇ GTFS-ФІДА: {status_label}",
            f"Критичних помилок (errors): {len(self.errors)}",
            f"Зауважень (warnings):        {len(self.warnings)}",
        ]
        if any(self.stats.values()):
            lines.append("-" * 60)
            lines.append("Перевірено сутностей:")
            for key, val in self.stats.items():
                lines.append(f"  * {key}: {val}")

        lines.append("-" * 60)
        if self.errors:
            lines.append("Критичні помилки цілісності/структури:")
            for idx, err in enumerate(self.errors, 1):
                lines.append(f"  [{idx}] {err}")
        else:
            lines.append("Критичних помилок не виявлено.")

        if self.warnings:
            lines.append("Зауваження та некритичні невідповідності:")
            for idx, warn in enumerate(self.warnings, 1):
                lines.append(f"  * {warn}")

        lines.append("=" * 60)
        return "\n".join(lines)

    def __str__(self) -> str:
        return self.format_summary()

    def __repr__(self) -> str:
        return f"<FeedValidationReport valid={self.is_valid} errors={len(self.errors)} warnings={len(self.warnings)}>"


def load_agency_timezone(path: str | Path) -> str:
    """
    Зчитує та валідує часову зону агентства з agency.txt.

    :param path: шлях до agency.txt
    :return: назва часової зони (наприклад, 'Europe/Kyiv')
    :raises ScheduleError: якщо файл не знайдено, поле agency_timezone відсутнє або зона некоректна
    """
    path = Path(path)
    if not path.exists():
        raise ScheduleError(f"Файл agency не знайдено: {path}")
    return parse_agency_timezone(read_csv(path))


def parse_agency_timezone(rows: Iterable[dict[str, str]]) -> str:
    """
    Бере та валідує часову зону з першого запису agency.txt.

    :param rows: рядки agency.txt (з read_csv або GtfsFeed.rows)
    :return: назва часової зони
    :raises ScheduleError: якщо поле agency_timezone відсутнє, зона некоректна або записів немає
    """
    for row in rows:
        tz_name = row.get('agency_timezone', '').strip()
        if not tz_name:
            raise ScheduleError("Поле 'agency_timezone' порожнє або відсутнє в agency.txt")
        try:
            ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, KeyError, ValueError):
            raise ScheduleError(f"Некоректна або невідома часова зона: '{tz_name}'") from None
        return tz_name

    raise ScheduleError("Файл agency.txt не містить жодного запису")


def get_timezone(tz_name: str) -> ZoneInfo:
    """
    Повертає об'єкт ZoneInfo для заданої назви часової зони.

    :param tz_name: назва часової зони за стандартом IANA (напр. 'Europe/Kyiv')
    :return: об'єкт ZoneInfo
    :raises ScheduleError: якщо назву зони не знайдено в базі даних IANA
    """
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        raise ScheduleError(f"Невідома або некоректна часова зона: '{tz_name}'") from None


WEEKDAY_COLUMNS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


def load_calendar(feed: GtfsFeed) -> ServiceCalendar:
    """
    Перетворює calendar.txt на ServiceCalendar {service_id: {дні тижня 0..6}}.
    Фід без calendar.txt дає порожній календар — тоді всі рейси вважаються щоденними.
    calendar_dates.txt (винятки за датами) поки не враховується.

    :param feed: відкритий GtfsFeed
    :return: ServiceCalendar
    :raises ScheduleError: якщо в calendar.txt немає service_id або колонки якогось дня тижня
    """
    if not feed.has('calendar.txt'):
        return ServiceCalendar()

    missing = {'service_id', *WEEKDAY_COLUMNS} - set(feed.header('calendar.txt'))
    if missing:
        raise ScheduleError(f"У calendar.txt відсутні обов'язкові колонки: {sorted(missing)}")

    days = {}
    for row in feed.rows('calendar.txt'):
        days[row['service_id']] = {i for i, day in enumerate(WEEKDAY_COLUMNS) if row[day].strip() == '1'}
    return ServiceCalendar(days)


REQUIRED_GTFS_HEADERS: dict[str, set[str]] = {
    'stops.txt': {'stop_id', 'stop_name', 'stop_lat', 'stop_lon'},
    'routes.txt': {'route_id', 'route_short_name', 'route_type'},
    'trips.txt': {'route_id', 'trip_id', 'service_id'},
    'stop_times.txt': {'trip_id', 'stop_id', 'arrival_time', 'departure_time', 'stop_sequence'},
}


def validate_feed(source: str | Path | GtfsFeed, strict: bool = False) -> FeedValidationReport:
    """
    Валідує структуру та посилальну цілісність GTFS-фіда.

    Перевіряє:
      - Наявність обов'язкових файлів та стовпців;
      - Коректність часової зони в agency.txt (якщо файл присутній);
      - Валідність даних зупинок у stops.txt (діапазони lat [-90, 90], lon [-180, 180]);
      - Посилальну цілісність: чи кожен stop_id зі stop_times існує в stops;
      - Посилальну цілісність: чи кожен route_id з trips існує в routes;
      - Посилальну цілісність: чи кожен trip_id зі stop_times існує в trips;
      - Коректність записів часу у stop_times.

    :param source: шлях до папки чи .zip з файлами GTFS або вже відкритий GtfsFeed
    :param strict: якщо True, негайно викидає виняток при критичних помилках
                   (StopNotFoundError, RouteNotFoundError, ScheduleError)
    :return: об'єкт FeedValidationReport зі списком знайдених помилок та попереджень
    :raises StopNotFoundError: у строгому режимі, якщо зупинку не знайдено
    :raises RouteNotFoundError: у строгому режимі, якщо маршрут не знайдено
    :raises ScheduleError: у строгому режимі, якщо файли, поля чи посилання на рейси некоректні
    """
    if not isinstance(source, GtfsFeed) and not Path(source).exists():
        # відсутній фід — не виняток, а звіт з переліком відсутніх обов'язкових файлів
        return _check_feed(GtfsFeed(source), strict)
    with open_feed(source) as feed:
        return _check_feed(feed, strict)


def _check_feed(feed: GtfsFeed, strict: bool) -> FeedValidationReport:
    """Проганяє всі перевірки validate_feed по відкритому фіду."""
    report = FeedValidationReport()

    #перевірка наявності обов'язкових файлів та колонок
    for filename, required_cols in REQUIRED_GTFS_HEADERS.items():
        if not feed.has(filename):
            msg = f"Обов'язковий файл {filename} відсутній у фіді"
            report.add_error(msg)
            if strict:
                raise ScheduleError(msg)
            continue

        try:
            header = feed.header(filename)
        except OSError as exc:
            msg = f"Помилка читання файлу {filename}: {exc}"
            report.add_error(msg)
            if strict:
                raise ScheduleError(msg) from exc
            continue

        if not header:
            msg = f"Файл {filename} порожній"
            report.add_error(msg)
            if strict:
                raise ScheduleError(msg)
            continue
        missing_cols = required_cols - set(header)
        if missing_cols:
            msg = f"У {filename} відсутні обов'язкові колонки: {sorted(missing_cols)}"
            report.add_error(msg)
            if strict:
                raise ScheduleError(msg)

    #перевірка часової зони агентства (agency.txt)
    if feed.has('agency.txt'):
        try:
            parse_agency_timezone(feed.rows('agency.txt'))
        except ScheduleError as exc:
            report.add_error(str(exc))
            if strict:
                raise

    #якщо критичні файли відсутні, подальшу перевірку цілісності припиняємо
    if not feed.has('stops.txt') or not feed.has('stop_times.txt'):
        return report

    #Валідація зупинок (stops.txt): наявність ID, валідність координат і назв
    known_stops: set[str] = set()
    for row in feed.rows('stops.txt'):
        stop_id = row.get('stop_id', '').strip()
        if stop_id:
            known_stops.add(stop_id)
        name = row.get('stop_name', '').strip()
        if not name and stop_id:
            report.add_warning(f"Зупинка '{stop_id}' має порожню назву stop_name")

        lat_str = row.get('stop_lat', '').strip()
        lon_str = row.get('stop_lon', '').strip()
        if lat_str and lon_str:
            try:
                lat = float(lat_str)
                lon = float(lon_str)
                if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                    msg = f"Зупинка '{stop_id}' має некоректні координати: lat={lat}, lon={lon}"
                    report.add_error(msg)
                    if strict:
                        raise ScheduleError(msg)
            except ValueError:
                msg = f"Зупинка '{stop_id}' має нечислові координати: lat='{lat_str}', lon='{lon_str}'"
                report.add_error(msg)
                if strict:
                    raise ScheduleError(msg)
    report.stats['stops_count'] = len(known_stops)

    #валідація маршрутів (routes.txt) та рейсів (trips.txt)
    known_routes: set[str] = set()
    if feed.has('routes.txt'):
        for row in feed.rows('routes.txt'):
            route_id = row.get('route_id', '').strip()
            if route_id:
                known_routes.add(route_id)
        report.stats['routes_count'] = len(known_routes)

    known_trips: set[str] = set()
    if feed.has('trips.txt'):
        missing_routes: set[str] = set()
        for row in feed.rows('trips.txt'):
            trip_id = row.get('trip_id', '').strip()
            if trip_id:
                known_trips.add(trip_id)
            route_id = row.get('route_id', '').strip()
            if route_id and route_id not in known_routes:
                missing_routes.add(route_id)

        report.stats['trips_count'] = len(known_trips)
        for missing in sorted(missing_routes):
            msg = f"Маршрут '{missing}' з trips.txt не знайдено у routes.txt"
            report.add_error(msg)
            if strict:
                raise RouteNotFoundError(msg)

    #валідація розкладу (stop_times.txt): зв'язок зі stops, trips та валідність часу
    missing_stops: set[str] = set()
    missing_trips: set[str] = set()
    stop_times_count = 0

    for row in feed.rows('stop_times.txt'):
        stop_times_count += 1
        stop_id = row.get('stop_id', '').strip()
        if stop_id and stop_id not in known_stops:
            missing_stops.add(stop_id)

        trip_id = row.get('trip_id', '').strip()
        if trip_id and known_trips and trip_id not in known_trips:
            missing_trips.add(trip_id)

        # Перевірка валідності форматів часу
        arr_str = row.get('arrival_time', '').strip()
        dep_str = row.get('departure_time', '').strip()
        if arr_str and dep_str:
            try:
                arr_min = time_to_minutes(arr_str)
                dep_min = time_to_minutes(dep_str)
                if dep_min < arr_min:
                    report.add_warning(
                        f"Рейс '{trip_id}', зупинка '{stop_id}': час відправлення ({dep_str}) "
                        f"раніший за час прибуття ({arr_str})"
                    )
            except ScheduleError:
                msg = f"Рейс '{trip_id}', зупинка '{stop_id}': некоректний формат часу arrival='{arr_str}', departure='{dep_str}'"
                report.add_error(msg)
                if strict:
                    raise ScheduleError(msg)

    report.stats['stop_times_count'] = stop_times_count

    for missing in sorted(missing_stops):
        msg = f"Зупинку '{missing}' зі stop_times.txt не знайдено у stops.txt"
        report.add_error(msg)
        if strict:
            raise StopNotFoundError(msg)

    for missing in sorted(missing_trips):
        msg = f"Рейс '{missing}' зі stop_times.txt не знайдено у trips.txt"
        report.add_error(msg)
        if strict:
            raise ScheduleError(msg)

    return report


DEFAULT_CACHE_FILENAME = ".network_cache.pkl"


def is_cache_valid(folder: str | Path, cache_file: str | Path) -> bool:
    """
    Перевіряє, чи файл кешу існує та чи він свіжіший за всі вихідні GTFS-файли (*.txt).

    :param folder: шлях до папки з файлами GTFS
    :param cache_file: шлях до файлу кешу
    :return: True, якщо кеш існує і жоден .txt файл не змінювався після нього
    """
    cache_path = Path(cache_file)
    folder_path = Path(folder)
    if not cache_path.exists():
        return False

    try:
        cache_mtime = cache_path.stat().st_mtime
        for txt_file in folder_path.glob("*.txt"):
            if txt_file.stat().st_mtime > cache_mtime:
                return False
        return True
    except OSError:
        return False


def save_network_cache(network: Network, cache_file: str | Path) -> None:
    """
    Зберігає об'єкт Network у бінарний кеш за допомогою pickle.

    :param network: побудована мережа
    :param cache_file: цільовий шлях до файлу кешу
    """
    cache_path = Path(cache_file)
    with open(cache_path, 'wb') as f:
        pickle.dump(network, f, protocol=pickle.HIGHEST_PROTOCOL)


def load_network_cache(cache_file: str | Path) -> Network:
    """
    Завантажує об'єкт Network із бінарного файлу кешу.

    :param cache_file: шлях до файлу кешу
    :return: відновлений об'єкт Network
    :raises OSError, pickle.PickleError: якщо файл пошкоджено або неможливо прочитати
    """
    cache_path = Path(cache_file)
    with open(cache_path, 'rb') as f:
        return pickle.load(f)


def load_network(
    source: str | Path | GtfsFeed,
    transfer_time: int = 5,
    strict_validation: bool = False,
    use_cache: bool = False,
    cache_filename: str = DEFAULT_CACHE_FILENAME,
) -> Network:
    """
    Завантажує GTFS-фід, визначає часову зону, календар і будує мережу.
    Фід відкривається один раз і для валідації, і для побудови мережі.
    Бінарний кеш підтримується лише для фіда-папки.

    :param source: шлях до папки чи .zip з GTFS (напр. data/gtfs_static, data/gtfs_kyiv.zip)
                   або вже відкритий GtfsFeed
    :param transfer_time: час на пересадку у хвилинах
    :param strict_validation: якщо True, валідатор викидає винятки при критичних помилках
    :param use_cache: якщо True, використовує збережений бінарний кеш за його наявності та свіжості
    :param cache_filename: ім'я файлу бінарного кешу
    :return: готовий Network із полями timezone, calendar та прикріпленим звітом validation_report
    :raises ScheduleError: якщо фіда за шляхом немає або zip пошкоджено
    """
    folder = source.path if isinstance(source, GtfsFeed) else Path(source)
    use_cache = use_cache and folder.is_dir()
    cache_path = folder / cache_filename

    if use_cache and is_cache_valid(folder, cache_path):
        try:
            cached = load_network_cache(cache_path)
            # кеш, збережений до появи календаря, не підходить — перебудовуємо
            if getattr(cached, 'calendar', None) is not None:
                return cached
        except Exception:
            # Якщо файл кешу пошкоджено, відкатуємося до стандартного завантаження
            pass

    with open_feed(source) as feed:
        report = validate_feed(feed, strict=strict_validation)

        stops = load_stops(feed)
        stop_times = group_stop_times(feed.iter_stop_times())
        trip_rows = [row for row in feed.rows('trips.txt') if row['trip_id'] in stop_times]

        routes = load_routes(feed, trip_rows, stop_times)
        trips = load_trips(trip_rows, routes, stop_times)
        network = build_network(stops, routes, trips, transfer_time)

        if feed.has('agency.txt'):
            network.timezone = parse_agency_timezone(feed.rows('agency.txt'))
        else:
            network.timezone = 'UTC'
        network.calendar = load_calendar(feed)

    network.validation_report = report

    if use_cache:
        try:
            save_network_cache(network, cache_path)
        except Exception:
            pass

    return network

StopTimeRecord = tuple[str, int, str, int, int]

def iter_stop_times(path: str | Path) -> Iterator[StopTimeRecord]:
    """
    Потоково читає stop_times.txt без завантаження всього файлу в пам'ять.

    :param path: шлях до файлу stop_times.txt
    :return: генератор кортежів (trip_id, stop_sequence, stop_id, arrival_min, departure_min)
    :raises FileNotFoundError: якщо файл за вказаним шляхом не існує
    :raises ScheduleError: якщо відсутні обов'язкові колонки або дані рядка некоректні
    """
    yield from parse_stop_times(read_csv(path), path)


def parse_stop_times(rows: Iterable[dict[str, str]], path: str | Path) -> Iterator[StopTimeRecord]:
    """
    Перетворює рядки stop_times.txt на типізовані записи (спільно для файлу і GtfsFeed).

    :param rows: рядки stop_times.txt у вигляді словників
    :param path: назва джерела для повідомлень про помилки
    :return: генератор кортежів (trip_id, stop_sequence, stop_id, arrival_min, departure_min)
    :raises ScheduleError: якщо відсутні обов'язкові колонки або дані рядка некоректні
    """
    for line_num, row in enumerate(rows, start=2):
        try:
            trip_id = row['trip_id'].strip()
            stop_id = row['stop_id'].strip()
            seq_str = row['stop_sequence'].strip()
            arr_str = row['arrival_time']
            dep_str = row['departure_time']
        except KeyError as exc:
            raise ScheduleError(
                f"У файлі {path} відсутня обов'язкова колонка: {exc}"
            ) from None

        if not trip_id or not stop_id:
            raise ScheduleError(
                f"Рядок {line_num} у {path}: порожній trip_id або stop_id"
            )

        try:
            stop_sequence = int(seq_str)
        except ValueError:
            raise ScheduleError(
                f"Рядок {line_num} у {path}: некоректний stop_sequence '{seq_str}'"
            ) from None

        if stop_sequence < 0:
            raise ScheduleError(
                f"Рядок {line_num} у {path}: від'ємний stop_sequence ({stop_sequence})"
            )

        arrival_min = time_to_minutes(arr_str)
        departure_min = time_to_minutes(dep_str)
        yield (trip_id, stop_sequence, stop_id, arrival_min, departure_min)


def load_stop_times(path: str | Path) -> dict[str, Schedule]:
    """
    Завантажує stop_times.txt і групує його за рейсами.

    :param path: шлях до stop_times.txt
    :return: словник {trip_id: [(stop_id, arrival_min, departure_min), ...]},
             зупинки кожного рейсу відсортовані за stop_sequence
    """
    return group_stop_times(iter_stop_times(path))


def group_stop_times(records: Iterable[StopTimeRecord]) -> dict[str, Schedule]:
    """
    Групує записи stop_times за рейсами.

    :param records: результат iter_stop_times() або GtfsFeed.iter_stop_times()
    :return: словник {trip_id: [(stop_id, arrival_min, departure_min), ...]},
             зупинки кожного рейсу відсортовані за stop_sequence
    """
    rows_by_trip: dict[str, list[tuple[int, str, int, int]]] = {}

    for trip_id, seq, stop_id, arrival, departure in records:
        rows_by_trip.setdefault(trip_id, []).append((seq, stop_id, arrival, departure))

    stop_times = {}
    for trip_id, rows in rows_by_trip.items():
        rows.sort()
        schedule = [(stop_id, arrival, departure) for _seq, stop_id, arrival, departure in rows]
        stop_times[trip_id] = fix_midnight(schedule)

    return stop_times


# Експорт використовує назви колонок календаря, визначені вище.
from .exporters import EXPORTERS, CsvExporter, Exporter, JsonExporter, export_network
from .synthetic import RadialRingBuilder
