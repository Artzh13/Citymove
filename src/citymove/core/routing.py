"""Пошук маршрутів за розкладом із транспортними й пішохідними ділянками."""

import heapq
from bisect import bisect_left
from dataclasses import dataclass, field
from itertools import count
from math import isfinite
from operator import itemgetter
from typing import NamedTuple

from ..domain import Network, PathNotFoundError, StopNotFoundError
from .graph import TransportGraph
from .metrics import (
    average_shortest_path_length,
    calculate_network_metrics,
    degree_centrality,
    network_diameter,
)

INF: float = 1e18
State = tuple[int, int]
_departure = itemgetter(0)


class Leg(NamedTuple):
    """Ділянка поїздки. Значення trip_id=None означає перехід пішки."""

    trip_id: str | None
    from_stop_id: str
    to_stop_id: str
    departure_min: float
    arrival_min: float


@dataclass
class Journey:
    """Результат пошуку з часом прибуття, штрафами та ділянками шляху."""

    cost: float
    arrival: float
    transfers: int
    legs: list[Leg] = field(default_factory=list)


@dataclass(eq=False, slots=True)
class _Label:
    state: State
    arrival: float
    surcharge: float
    departure: float
    previous: "_Label | None" = None
    active: bool = True


def _build_journey(graph: TransportGraph, label: _Label) -> Journey:
    cost = label.arrival + label.surcharge
    arrival = label.arrival
    hops: list[Leg] = []
    while label.previous is not None:
        stop, mode = label.state
        trip_id = graph.trip_ids[mode] if mode < len(graph.trip_ids) else None
        hops.append(Leg(trip_id, graph.stop_ids[label.previous.state[0]], graph.stop_ids[stop],
                        label.departure, label.arrival))
        label = label.previous

    legs: list[Leg] = []
    for hop in reversed(hops):
        if hop.trip_id is not None and legs and legs[-1].trip_id == hop.trip_id:
            previous = legs[-1]
            legs[-1] = Leg(hop.trip_id, previous.from_stop_id, hop.to_stop_id,
                           previous.departure_min, hop.arrival_min)
        else:
            legs.append(hop)
    boardings = sum(leg.trip_id is not None for leg in legs)
    return Journey(cost, arrival, max(boardings - 1, 0), legs)


def _search(graph: TransportGraph, start_stop_id: str, end_stop_id: str,
            time_0: float, penalty: float) -> Journey:
    if not isfinite(time_0):
        raise ValueError("Час відправлення має бути скінченним.")
    if not isfinite(penalty) or penalty < 0:
        raise ValueError("Штраф за пересадку має бути скінченним і невід'ємним.")
    for stop_id in (start_stop_id, end_stop_id):
        if stop_id not in graph.stop_to_idx:
            raise StopNotFoundError(stop_id)
    start, end = graph.stop_to_idx[start_stop_id], graph.stop_to_idx[end_stop_id]
    before_ride = len(graph.trip_ids)
    after_ride = before_ride + 1
    serial = count()
    queue: list[tuple[float, float, int, int, int, _Label]] = []
    labels_by_state: dict[State, list[_Label]] = {}

    def enqueue(state: State, arrival: float, surcharge: float, departure: float,
                previous: _Label | None) -> None:
        # Раніше прибуття з більшим штрафом може встигнути на рейс, якого інший шлях не встигне.
        labels = labels_by_state.setdefault(state, [])
        if any(old.arrival <= arrival and old.surcharge <= surcharge for old in labels):
            return
        retained = []
        for old in labels:
            if arrival <= old.arrival and surcharge <= old.surcharge:
                old.active = False
            else:
                retained.append(old)
        label = _Label(state, arrival, surcharge, departure, previous)
        retained.append(label)
        labels_by_state[state] = retained
        stop, mode = state
        heapq.heappush(queue, (arrival + surcharge, arrival, stop, mode, next(serial), label))

    enqueue((start, before_ride), time_0, 0.0, time_0, None)
    while queue:
        _, now, stop, mode, _, label = heapq.heappop(queue)
        if not label.active:
            continue
        if stop == end:
            return _build_journey(graph, label)
        rides = graph.rides[stop]
        first = bisect_left(rides, now, key=_departure)
        for index in range(first, len(rides)):
            departure, duration, trip, destination = rides[index]
            if duration < 0:
                continue
            surcharge = label.surcharge + (penalty if mode not in (before_ride, trip) else 0)
            enqueue((destination, trip), departure + duration, surcharge, departure, label)
        walk_mode = before_ride if mode == before_ride else after_ride
        for destination, duration in graph.walks[stop]:
            enqueue((destination, walk_mode), now + duration, label.surcharge, now, label)

    raise PathNotFoundError(start_stop_id, end_stop_id)


def find_journey(network: Network, start_stop_id: str, end_stop_id: str, time_0: float,
                 penalty: float = 0, weekday: int | None = None, *, max_walk_m: float = 0,
                 walk_kmh: float = 4.5) -> Journey:
    """Шукає поїздку за розкладом. Для повторних запитів використовуй TransportRouter."""
    graph = TransportGraph(network, max_walk_m, walk_kmh, weekday)
    return _search(graph, start_stop_id, end_stop_id, time_0, penalty)


def shortest_path_from(network: Network, start_stop_id: str, end_stop_id: str,
                       time_0: float, penalty: float = 0) -> float:
    """Повертає узагальнений час прибуття зі штрафами за пересадки."""
    return find_journey(network, start_stop_id, end_stop_id, time_0, penalty).cost


class TransportRouter:
    """Повторно використовує підготовлений граф для запитів до однієї мережі."""

    def __init__(self, network: Network, transfer_penalty: float = 5.0,
                 weekday: int | None = None, *, max_walk_m: float = 0,
                 walk_kmh: float = 4.5) -> None:
        self.network = network
        self.transfer_penalty = transfer_penalty
        self.weekday = weekday
        self.max_walk_m = max_walk_m
        self.walk_kmh = walk_kmh
        self.refresh_graph()

    def _graph_key(self) -> tuple:
        network = self.network
        days = None
        if self.weekday is not None:
            days = frozenset(network.calendar.days), network.calendar.services_on(self.weekday)
        coordinates = tuple((s.lat, s.lon) for s in network) if self.max_walk_m > 0 else ()
        return (id(network), network.routing_version, tuple(network.stops),
                tuple(network.trips.items()), id(network.edges), self.weekday, days,
                self.max_walk_m, self.walk_kmh, coordinates)

    def refresh_graph(self) -> None:
        """Перебудовує граф після ручної правки розкладу всередині рейсу."""
        self.graph = TransportGraph(self.network, self.max_walk_m, self.walk_kmh, self.weekday)
        self._cached_key = self._graph_key()

    def refresh_graph_if_needed(self) -> bool:
        """Оновлює застарілий граф і повертає True, якщо його перебудовано."""
        if self._cached_key == self._graph_key():
            return False
        self.refresh_graph()
        return True

    def journey(self, start_stop_id: str, end_stop_id: str,
                time_0: float, penalty: float | None = None) -> Journey:
        """Повертає маршрут, повторно використовуючи граф тієї ж мережі та дня."""
        self.refresh_graph_if_needed()
        effective_penalty = self.transfer_penalty if penalty is None else penalty
        return _search(self.graph, start_stop_id, end_stop_id, time_0, effective_penalty)

    def shortest_path_from(self, start_stop_id: str, end_stop_id: str,
                           time_0: float, penalty: float | None = None) -> float:
        """Повертає узагальнений час прибуття зі штрафами."""
        return self.journey(start_stop_id, end_stop_id, time_0, penalty).cost

    def degree_centrality(self, normalized: bool = True, directed: bool = False) -> dict[str, float]:
        """Повертає ступеневу центральність зупинок."""
        return degree_centrality(self.network, normalized=normalized, directed=directed)

    def network_diameter(self, directed: bool = False, ignore_disconnected: bool = False) -> int | float:
        """Повертає діаметр топології мережі."""
        return network_diameter(self.network, directed=directed, ignore_disconnected=ignore_disconnected)

    def average_shortest_path_length(self, directed: bool = False,
                                     ignore_disconnected: bool = False) -> float:
        """Повертає середню кількість перегонів у найкоротшому шляху."""
        return average_shortest_path_length(self.network, directed=directed,
                                            ignore_disconnected=ignore_disconnected)

    def network_metrics(self) -> dict[str, float | dict[str, float]]:
        """Збирає топологічні метрики мережі."""
        return calculate_network_metrics(self.network)
