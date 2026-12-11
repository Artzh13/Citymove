"""Спільні операції CityMove для консольного й графічного інтерфейсів."""

from pathlib import Path

from .core import Journey, TransportRouter, calculate_network_metrics
from .dataio import FeedValidationReport, export_network, load_network, validate_feed
from .domain import Network, Route, Schedule, StopNotFoundError, Trip
from .infra import Settings, logger, memoize


class CachedRouter:
    """Кешує результати пошуку, поки транспортний граф актуальний."""

    def __init__(self, router: TransportRouter) -> None:
        self.router = router
        self.search = memoize(self._search, maxsize=512)

    def _search(self, origin: str, destination: str, time: float, penalty: float) -> Journey:
        return self.router.journey(origin, destination, time, penalty)

    def journey(self, origin: str, destination: str, time: float, penalty: float,
                weekday: int | None = None) -> Journey:
        """Шукає маршрут за розкладом вибраного дня."""
        self.router.weekday = weekday
        if self.router.refresh_graph_if_needed():
            self.search.cache_clear()
        return self.search(origin, destination, time, penalty)

    def clear(self) -> None:
        """Оновлює граф після ручної правки й очищає збережені маршрути."""
        self.router.refresh_graph()
        self.search.cache_clear()


class CityMoveService:
    """Керує мережею, маршрутизатором і розкладом одного фіда."""

    def __init__(self, network: Network, settings: Settings) -> None:
        self.network = network
        self.settings = settings
        self._router: CachedRouter | None = None
        self._schedule: Schedule | None = None
        self._schedule_version = -1

    @classmethod
    def from_feed(cls, source: str | Path, settings: Settings) -> "CityMoveService":
        """Створює сервіс із локального GTFS-фіда."""
        network = load_network(source, transfer_time=settings.transfer_penalty_min, use_cache=True)
        return cls(network, settings)

    @staticmethod
    def validate(source: str | Path) -> FeedValidationReport:
        """Повертає звіт валідації GTFS-фіда."""
        return validate_feed(source)

    def find_stop(self, query: str) -> str:
        """Знаходить зупинку за ID або назвою."""
        if query in self.network.stops:
            return query
        matches = [s.stop_id for s in self.network.stops.values() if s.name.lower() == query.lower()]
        if not matches:
            raise StopNotFoundError(query)
        if len(matches) > 1:
            logger.warning("Назві '%s' відповідає %d зупинок, обрано %s: %s",
                           query, len(matches), matches[0], matches)
        return matches[0]

    def routes_at(self, stop_id: str) -> list[Route]:
        """Повертає маршрути, рейси яких проходять через зупинку."""
        return self.network.routes_at(stop_id)

    def active_trips(self, time: float, weekday: int) -> list[Trip]:
        """Повертає активні рейси поточного й попереднього дня."""
        if (self._schedule is None or self._schedule_version != self.network.routing_version
                or self._schedule.calendar is not self.network.calendar):
            self._schedule = Schedule(self.network, self.network.calendar)
            self._schedule_version = self.network.routing_version
        return self._schedule.active_trips(time, weekday)

    def routing(self, weekday: int | None = None) -> CachedRouter:
        """Готує один кеш маршрутизації для мережі."""
        if self._router is None:
            self._router = CachedRouter(TransportRouter(
                self.network, transfer_penalty=self.settings.transfer_penalty_min,
                weekday=weekday, max_walk_m=self.settings.max_walking_distance_m,
                walk_kmh=self.settings.walking_speed_kmh,
            ))
        return self._router

    def journey(self, origin: str, destination: str, time: float, penalty: float | None = None,
                weekday: int | None = None) -> Journey:
        """Будує маршрут із параметрами, переданими під час запуску."""
        effective_penalty = self.settings.transfer_penalty_min if penalty is None else penalty
        return self.routing(weekday).journey(origin, destination, time, effective_penalty, weekday)

    def network_metrics(self) -> dict[str, float | dict[str, float]]:
        """Обчислює показники топології без побудови розкладу маршрутизації."""
        return calculate_network_metrics(self.network)

    def export(self, fmt: str, path: str | Path) -> None:
        """Експортує поточну мережу у вибраному форматі."""
        export_network(self.network, fmt, path)
