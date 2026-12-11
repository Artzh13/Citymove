"""Агрегат мережі та індекси графа."""
import copy
from bisect import insort
from collections import deque
from typing import Iterable, Iterator
from .entities import Edge, Route, Stop, Trip
from .errors import DuplicateEntityError, ScheduleError, StopNotFoundError, DisconnectedNetworkError
from .schedule import ServiceCalendar

class Network:
    """
    Головний контейнер (агрегат), який зберігає стан транспортної системи
    і стежить за її цілісністю. Підтримує протокол контейнера:
    `len(network)` — кількість зупинок, `"s1" in network` / `stop in network`,
    `for stop in network` — обхід об'єктів Stop.

    Атрибути:
        stops (dict[str, Stop]): Словник усіх зупинок, де ключ - ID зупинки, значення — об'єкт Stop.
        routes (dict[str, Route]): Словник усіх маршрутів, де ключ - ID маршруту, значення - об'єкт Route.
        trips (dict[str, Trip]): Словник усіх рейсів, де ключ - ID рейсу, значення - об'єкт Trip.
        transfer_time (int): Час на пересадку між рейсами у хвилинах (за замовчуванням 5 хвилин).
        edges (dict[str, list[tuple[str, int, int, str]]]): Список суміжності графа для алгоритму Дейкстри.
            Формат: {from_stop_id: [(to_stop_id, departure_min, travel_min, trip_id), ...]},
            кожен список відсортований за часом відправлення.
        calendar (ServiceCalendar): Дні курсування рейсів (заповнюється з calendar.txt).
    """

    def __init__(self, transfer_time: int = 5) -> None:
        """Ініціалізує порожню транспортну мережу із заданим часом на пересадку у хвилинах."""
        self.stops: dict[str, Stop] = {}
        self.routes: dict[str, Route] = {}
        self.trips: dict[str, Trip] = {}
        self.transfer_time: int = transfer_time
        self.calendar: ServiceCalendar = ServiceCalendar()

        self.edges: dict[str, list[Edge]] = {}
        self.timezone: str = "UTC"
        self._routes_by_stop: dict[str, set[str]] = {}
        self._routing_version = 0

    @property
    def routing_version(self) -> int:
        """Версія зупинок і рейсів для оновлення збереженого графа."""
        return getattr(self, "_routing_version", 0)

    # ── протокол контейнера ──

    def __len__(self) -> int:
        """Повертає кількість зупинок у мережі."""
        return len(self.stops)

    def __contains__(self, item: object) -> bool:
        """Перевіряє, чи є зупинка в мережі. Приймає як об'єкт Stop, так і рядок stop_id."""
        if isinstance(item, Stop):
            return item.stop_id in self.stops
        if isinstance(item, str):
            return item in self.stops
        return False

    def __iter__(self) -> Iterator[Stop]:
        """Обходить усі зупинки мережі."""
        return iter(self.stops.values())

    def __repr__(self) -> str:
        return (f"Network(stops={len(self.stops)}, routes={len(self.routes)}, "
                f"trips={len(self.trips)}, transfer_time={self.transfer_time})")

    # ── додавання об'єктів ──

    def add_node(self, stop: Stop) -> None:
        """
        Додає нову зупинку (вузол) до мережі.

        Винятки:
            DuplicateEntityError: Якщо зупинка з таким ID вже існує (є підкласом ValueError).
        """
        if stop.stop_id in self.stops:
            raise DuplicateEntityError("Зупинка", stop.stop_id)
        self.stops[stop.stop_id] = stop
        self.edges.setdefault(stop.stop_id, [])
        self._routing_version = self.routing_version + 1

    def add_route(self, route: Route) -> None:
        """
        Додає новий маршрут до мережі.

        Винятки:
            DuplicateEntityError: Якщо маршрут із таким ID вже існує.
            StopNotFoundError: Якщо якась із зупинок маршруту відсутня в мережі.
        """
        if route.route_id in self.routes:
            raise DuplicateEntityError("Маршрут", route.route_id)
        self._require_stops(route)
        self.routes[route.route_id] = route

    def add_trip(self, trip: Trip) -> None:
        """
        Додає новий рейс до мережі та будує для нього ребра графа.

        Винятки:
            DuplicateEntityError: Якщо рейс із таким ID вже існує.
            ScheduleError: Якщо маршрут рейсу не зареєстрований у мережі або розклад некоректний.
            StopNotFoundError: Якщо зупинки з розкладу немає в мережі.
        """
        if trip.trip_id in self.trips:
            raise DuplicateEntityError("Рейс", trip.trip_id)
        if trip.route.route_id not in self.routes:
            raise ScheduleError(f"Маршрут '{trip.route.route_id}' для рейсу не знайдено.")
        self._require_stops(stop_id for stop_id, _, _ in trip.stop_times)
        trip.validate_schedule()

        self.trips[trip.trip_id] = trip
        for from_stop, edge in trip.edges():
            insort(self.edges.setdefault(from_stop, []), edge, key=lambda e: e.departure)
        for stop_id, _, _ in trip.stop_times:
            self._routes_by_stop.setdefault(stop_id, set()).add(trip.route.route_id)
        self._routing_version = self.routing_version + 1

    def routes_at(self, stop_id: str) -> list[Route]:
        """Повертає маршрути рейсів, що проходять через задану зупинку."""
        if stop_id not in self.stops:
            raise StopNotFoundError(stop_id)
        return [self.routes[r] for r in sorted(self._routes_by_stop.get(stop_id, set()))]

    def _rebuild_route_index(self) -> None:
        """Відновлює індекс після каскадного видалення рейсів."""
        self._routes_by_stop.clear()
        for trip in self.trips.values():
            for stop_id, _, _ in trip.stop_times:
                self._routes_by_stop.setdefault(stop_id, set()).add(trip.route.route_id)

    def _require_stops(self, stop_ids: Iterable[str]) -> None:
        """Викидає StopNotFoundError для першої зупинки, якої немає в мережі."""
        for stop_id in stop_ids:
            if stop_id not in self.stops:
                raise StopNotFoundError(stop_id)

    # ── зв'язність графа ──

    def _undirected_adjacency(self) -> dict[str, set[str]]:
        """Будує неорієнтований граф сусідства зупинок з ребер edges."""
        adjacency: dict[str, set[str]] = {stop_id: set() for stop_id in self.stops}
        for from_stop, edges in self.edges.items():
            for to_stop, *_ in edges:
                if from_stop in adjacency and to_stop in adjacency and from_stop != to_stop:
                    adjacency[from_stop].add(to_stop)
                    adjacency[to_stop].add(from_stop)
        return adjacency

    @staticmethod
    def _reachable(adjacency: dict[str, set[str]], start: str, excluded: str | None = None) -> set[str]:
        """BFS: повертає множину вершин, досяжних зі start, оминаючи вершину excluded."""
        visited = {start}
        queue = deque([start])
        while queue:
            current = queue.popleft()
            for neighbor in adjacency[current]:
                if neighbor != excluded and neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)
        return visited

    def is_connected(self) -> bool:
        """Перевіряє (слабку) зв'язність мережі: з будь-якої зупинки можна дістатися будь-якої іншої."""
        if not self.stops:
            return True
        adjacency = self._undirected_adjacency()
        start = next(iter(self.stops))
        return len(self._reachable(adjacency, start)) == len(self.stops)

    def _is_cut_vertex(self, stop_id: str) -> bool:
        """
        Перевіряє, чи є зупинка «мостом» (точкою зчленування): чи розпадуться її сусіди
        на різні компоненти, якщо цю зупинку прибрати. Решта мережі не враховується,
        тож перевірка коректна і для мереж, які вже складаються з кількох частин.
        """
        adjacency = self._undirected_adjacency()
        neighbors = adjacency[stop_id]
        if len(neighbors) < 2:
            return False
        reachable = self._reachable(adjacency, next(iter(neighbors)), excluded=stop_id)
        return not neighbors <= reachable

    # ── вилучення об'єктів ──

    def remove_node(self, stop_id: str) -> None:
        """
        Видаляє зупинку з мережі разом із пов'язаними рейсами, маршрутами та ребрами.

        Винятки:
            StopNotFoundError: Якщо зупинку не знайдено.
            DisconnectedNetworkError: Якщо видалення зупинки розірве зв'язок між її сусідами.
        """
        if stop_id not in self.stops:
            raise StopNotFoundError(stop_id)
        if self._is_cut_vertex(stop_id):
            raise DisconnectedNetworkError(
                f"Видалення зупинки '{stop_id}' призведе до розриву транспортної мережі"
            )

        # Рейси, розклад яких проходить через зупинку, та маршрути з цією зупинкою
        removed_trips = {trip_id for trip_id, trip in self.trips.items()
                         if any(st[0] == stop_id for st in trip.stop_times)}
        removed_routes = {route_id for route_id, route in self.routes.items() if stop_id in route}
        # рейси видалених маршрутів теж стають недійсними
        removed_trips |= {trip_id for trip_id, trip in self.trips.items()
                          if trip.route.route_id in removed_routes}

        for trip_id in removed_trips:
            del self.trips[trip_id]
        for route_id in removed_routes:
            del self.routes[route_id]

        del self.stops[stop_id]
        self.edges.pop(stop_id, None)
        # прибираємо вхідні ребра та ребра видалених рейсів, щоб у графі не лишилось «висячих» trip_id
        for from_stop, edges in self.edges.items():
            self.edges[from_stop] = [e for e in edges if e[0] != stop_id and e[3] not in removed_trips]

        self._rebuild_route_index()
        self._routing_version = self.routing_version + 1

    def copy(self) -> 'Network':
        """Повертає незалежну глибоку копію мережі (Prototype) для сценарного аналізу."""
        return copy.deepcopy(self)
