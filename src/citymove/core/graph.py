"""Адаптер транспортної мережі до індексованого графа."""

from collections import Counter, defaultdict
from math import isfinite

import numpy as np

from ..domain import Network, Trip

Graph = list[list[tuple[float, float, int, int]]]


def active_trips(network: Network, weekday: int | None = None) -> list[Trip]:
    """Повертає рейси дня 0..6 або всі рейси, якщо weekday не задано."""
    if weekday is None:
        return list(network.trips.values())
    if weekday not in range(7):
        raise ValueError("День тижня має бути від 0 (понеділок) до 6 (неділя).")
    return [trip for trip in network.trips.values()
            if network.calendar.is_active(trip.service_id, weekday)]


class TransportGraph:
    """Індексує рейси й переходи для заданого дня та межі ходьби."""

    def __init__(self, network: Network, max_walk_m: float = 0, walk_kmh: float = 4.5,
                 weekday: int | None = None) -> None:
        if not isfinite(max_walk_m) or max_walk_m < 0:
            raise ValueError("Межа ходьби має бути скінченною і невід'ємною.")
        if not isfinite(walk_kmh) or walk_kmh <= 0:
            raise ValueError("Швидкість ходьби має бути скінченною і додатною.")
        trips = active_trips(network, weekday)
        self.stop_ids = list(network.stops)
        self.stop_to_idx = {sid: i for i, sid in enumerate(self.stop_ids)}
        self.trip_ids = list(network.trips)
        self.trip_to_idx = {tid: i for i, tid in enumerate(self.trip_ids)}
        self.rides: Graph = [[] for _ in self.stop_ids]
        self.walks: list[list[tuple[int, float]]] = [[] for _ in self.stop_ids]

        # У старих або вручну змінених мережах індекс edges може відставати від розкладу.
        active_ids = {trip.trip_id for trip in trips}
        indexed = defaultdict(list)
        for origin, edges in network.edges.items():
            for edge in edges:
                if edge[3] in active_ids:
                    indexed[edge[3]].append((origin, edge))
        for trip in trips:
            schedule = list(trip.edges())
            edges = indexed.get(trip.trip_id, [])
            if edges != schedule and (
                len(edges) != len(schedule) or Counter(edges) != Counter(schedule)
            ):
                edges = schedule
            for origin, (destination, departure, duration, tid) in edges:
                self._add_ride(origin, destination, departure, duration, self.trip_to_idx[tid])
        for edges in self.rides:
            edges.sort(key=lambda edge: (edge[0], edge[2]))

        if max_walk_m > 0:
            from .matrices import walking_matrix

            times = walking_matrix(list(network.stops.values()), max_walk_m, walk_kmh)
            np.fill_diagonal(times, np.inf)
            origins, destinations = np.nonzero(np.isfinite(times))
            for origin, destination in zip(origins, destinations):
                self.walks[origin].append((int(destination), float(times[origin, destination])))

    def _add_ride(self, origin: str, destination: str, departure: float, duration: float,
                  trip_index: int) -> None:
        source = self.stop_to_idx.get(origin)
        target = self.stop_to_idx.get(destination)
        if source is not None and target is not None:
            self.rides[source].append((float(departure), float(duration), trip_index, target))


def build_graph(network: Network, weekday: int | None = None) -> tuple[dict[str, int], int, Graph]:
    """Повертає індекс зупинок, кількість рейсів і старий формат списку суміжності."""
    graph = TransportGraph(network, weekday=weekday)
    return graph.stop_to_idx, len(graph.trip_ids), graph.rides
