"""Валідатор GTFS-фіда на правилах (Strategy + Chain of Responsibility, роль B)."""

from abc import ABC, abstractmethod
from collections.abc import Iterable
from pathlib import Path

from ..domain import RouteNotFoundError, ScheduleError, StopNotFoundError
from .feed import GtfsFeed, open_feed
from .readers import parse_agency_timezone, time_to_minutes

REQUIRED_GTFS_HEADERS: dict[str, set[str]] = {
    "stops.txt": {"stop_id", "stop_name", "stop_lat", "stop_lon"},
    "routes.txt": {"route_id", "route_short_name", "route_type"},
    "trips.txt": {"route_id", "trip_id", "service_id"},
    "stop_times.txt": {"trip_id", "stop_id", "arrival_time", "departure_time", "stop_sequence"},
}


class FeedValidationReport:
    """
    Звіт за результатами валідації GTFS-фіда.

    Атрибути:
        strict (bool): Якщо True, add_error одразу підіймає виняток.
        errors (list[str]): Список критичних помилок цілісності або структури.
        warnings (list[str]): Список некритичних зауважень (напр. порожні необов'язкові поля).
        stats (dict[str, int]): Лічильники перевірених сутностей фіда.
    """

    def __init__(self, strict: bool = False) -> None:
        self.strict = strict
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.stats: dict[str, int] = {
            "stops_count": 0,
            "routes_count": 0,
            "trips_count": 0,
            "stop_times_count": 0,
        }

    @property
    def is_valid(self) -> bool:
        """Повертає True, якщо немає критичних помилок у фіді."""
        return len(self.errors) == 0

    def add_error(self, message: str, exc: Exception | None = None) -> None:
        """Додає повідомлення про помилку у звіт; у strict-режимі кидає exc або ScheduleError."""
        self.errors.append(message)
        if self.strict:
            raise exc if exc is not None else ScheduleError(message)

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
            for warn in self.warnings:
                lines.append(f"  * {warn}")

        lines.append("=" * 60)
        return "\n".join(lines)

    def __str__(self) -> str:
        return self.format_summary()

    def __repr__(self) -> str:
        return (
            f"<FeedValidationReport valid={self.is_valid} "
            f"errors={len(self.errors)} warnings={len(self.warnings)}>"
        )


class Rule(ABC):
    """Базова стратегія перевірки GTFS-фіда в ланцюжку валідації (Strategy)."""

    critical: bool = False

    @abstractmethod
    def check(self, feed: GtfsFeed, report: FeedValidationReport) -> None:
        """Виконує перевірку фіда й записує зауваження або помилки у звіт."""


class RequiredColumnsRule(Rule):
    """Перевіряє наявність обов'язкових файлів фіда та необхідних колонок у них."""

    critical = True

    def check(self, feed: GtfsFeed, report: FeedValidationReport) -> None:
        for filename, required_cols in REQUIRED_GTFS_HEADERS.items():
            if not feed.has(filename):
                report.add_error(f"Обов'язковий файл {filename} відсутній у фіді")
                continue

            try:
                header = feed.header(filename)
            except OSError as exc:
                msg = f"Помилка читання файлу {filename}: {exc}"
                report.add_error(msg, ScheduleError(msg))
                continue

            if not header:
                report.add_error(f"Файл {filename} порожній")
                continue

            missing_cols = required_cols - set(header)
            if missing_cols:
                report.add_error(f"У {filename} відсутні обов'язкові колонки: {sorted(missing_cols)}")


class AgencyTimezoneRule(Rule):
    """Перевіряє коректність часової зони IANA в agency.txt, якщо файл присутній."""

    def check(self, feed: GtfsFeed, report: FeedValidationReport) -> None:
        if not feed.has("agency.txt"):
            return
        try:
            parse_agency_timezone(feed.rows("agency.txt"))
        except ScheduleError as exc:
            report.add_error(str(exc), exc)


class StopsRule(Rule):
    """Перевіряє назви та географічні координати зупинок у stops.txt."""

    def check(self, feed: GtfsFeed, report: FeedValidationReport) -> None:
        if not feed.has("stops.txt"):
            return

        known_stops: set[str] = set()
        for row in feed.rows("stops.txt"):
            stop_id = row.get("stop_id", "").strip()
            if stop_id:
                known_stops.add(stop_id)

            name = row.get("stop_name", "").strip()
            if not name and stop_id:
                report.add_warning(f"Зупинка '{stop_id}' має порожню назву stop_name")

            lat_str = row.get("stop_lat", "").strip()
            lon_str = row.get("stop_lon", "").strip()
            if lat_str and lon_str:
                try:
                    lat = float(lat_str)
                    lon = float(lon_str)
                except ValueError:
                    report.add_error(
                        f"Зупинка '{stop_id}' має нечислові координати: lat='{lat_str}', lon='{lon_str}'"
                    )
                    continue
                if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                    report.add_error(f"Зупинка '{stop_id}' має некоректні координати: lat={lat}, lon={lon}")

        report.stats["stops_count"] = len(known_stops)


class TripRoutesRule(Rule):
    """Перевіряє посилання route_id у trips.txt на наявні маршрути в routes.txt."""

    def check(self, feed: GtfsFeed, report: FeedValidationReport) -> None:
        if not feed.has("routes.txt") or not feed.has("trips.txt"):
            return

        known_routes = {row.get("route_id", "").strip() for row in feed.rows("routes.txt")}
        known_routes.discard("")
        report.stats["routes_count"] = len(known_routes)

        known_trips: set[str] = set()
        missing_routes: set[str] = set()
        for row in feed.rows("trips.txt"):
            trip_id = row.get("trip_id", "").strip()
            if trip_id:
                known_trips.add(trip_id)
            route_id = row.get("route_id", "").strip()
            if route_id and route_id not in known_routes:
                missing_routes.add(route_id)

        report.stats["trips_count"] = len(known_trips)
        for missing in sorted(missing_routes):
            msg = f"Маршрут '{missing}' з trips.txt не знайдено у routes.txt"
            report.add_error(msg, RouteNotFoundError(msg))


class StopRefsRule(Rule):
    """Перевіряє посилальну цілісність stop_id і trip_id зі stop_times.txt."""

    def check(self, feed: GtfsFeed, report: FeedValidationReport) -> None:
        if not feed.has("stops.txt") or not feed.has("stop_times.txt"):
            return

        known_stops = {row.get("stop_id", "").strip() for row in feed.rows("stops.txt")}
        known_stops.discard("")

        known_trips: set[str] = set()
        if feed.has("trips.txt"):
            known_trips = {row.get("trip_id", "").strip() for row in feed.rows("trips.txt")}
            known_trips.discard("")

        missing_stops: set[str] = set()
        missing_trips: set[str] = set()
        for row in feed.rows("stop_times.txt"):
            stop_id = row.get("stop_id", "").strip()
            if stop_id and stop_id not in known_stops:
                missing_stops.add(stop_id)

            trip_id = row.get("trip_id", "").strip()
            if trip_id and known_trips and trip_id not in known_trips:
                missing_trips.add(trip_id)

        for missing in sorted(missing_stops):
            report.add_error(
                f"Зупинку '{missing}' зі stop_times.txt не знайдено у stops.txt",
                StopNotFoundError(missing),
            )
        for missing in sorted(missing_trips):
            report.add_error(f"Рейс '{missing}' зі stop_times.txt не знайдено у trips.txt")


class StopTimesRule(Rule):
    """Перевіряє коректність форматів часу та послідовність arrival/departure у stop_times.txt."""

    def check(self, feed: GtfsFeed, report: FeedValidationReport) -> None:
        if not feed.has("stop_times.txt"):
            return

        stop_times_count = 0
        for row in feed.rows("stop_times.txt"):
            stop_times_count += 1
            trip_id = row.get("trip_id", "").strip()
            stop_id = row.get("stop_id", "").strip()
            arr_str = row.get("arrival_time", "").strip()
            dep_str = row.get("departure_time", "").strip()
            if not arr_str or not dep_str:
                continue
            try:
                arr_min = time_to_minutes(arr_str)
                dep_min = time_to_minutes(dep_str)
            except ScheduleError:
                report.add_error(
                    f"Рейс '{trip_id}', зупинка '{stop_id}': некоректний формат часу "
                    f"arrival='{arr_str}', departure='{dep_str}'"
                )
                continue
            if dep_min < arr_min:
                report.add_warning(
                    f"Рейс '{trip_id}', зупинка '{stop_id}': час відправлення ({dep_str}) "
                    f"раніший за час прибуття ({arr_str})"
                )

        report.stats["stop_times_count"] = stop_times_count


RULES: tuple[Rule, ...] = (
    RequiredColumnsRule(),
    AgencyTimezoneRule(),
    StopsRule(),
    TripRoutesRule(),
    StopRefsRule(),
    StopTimesRule(),
)


def _run_rules(feed: GtfsFeed, strict: bool, rules: Iterable[Rule]) -> FeedValidationReport:
    """Проганяє ланцюжок правил валідації по відкритому фіду."""
    report = FeedValidationReport(strict=strict)
    for rule in rules:
        rule.check(feed, report)
        if rule.critical and not report.is_valid:
            break
    return report


def validate_feed(
    source: str | Path | GtfsFeed,
    strict: bool = False,
    rules: Iterable[Rule] = RULES,
) -> FeedValidationReport:
    """
    Валідує структуру та посилальну цілісність GTFS-фіда через ланцюжок правил Rule.

    :param source: шлях до папки чи .zip з файлами GTFS або вже відкритий GtfsFeed
    :param strict: якщо True, негайно кидає виняток при критичній помилці
    :param rules: набір правил перевірки (за замовчуванням стандартний ланцюжок RULES)
    :return: об'єкт FeedValidationReport зі статистикою, помилками та зауваженнями
    :raises StopNotFoundError, RouteNotFoundError, ScheduleError: у строгому режимі
    """
    if not isinstance(source, GtfsFeed) and not Path(source).exists():
        # відсутній фід — не виняток, а звіт з переліком відсутніх обов'язкових файлів
        return _run_rules(GtfsFeed(source), strict, rules)
    with open_feed(source) as feed:
        return _run_rules(feed, strict, rules)
