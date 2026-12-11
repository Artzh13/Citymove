"""Генератор радіально-кільцевої транспортної мережі."""

from math import cos, sin, tau
from typing import Self

from ..domain import Network, Route, Stop, TransportFactory, Trip


class RadialRingBuilder:
    """Налаштовує кількість зупинок, променів, кілець і частоту рейсів."""

    def __init__(self) -> None:
        self._n, self._spokes, self._ring_routes = 25, 8, 2
        self._headway, self._step = 10, 3

    def stops(self, n: int) -> Self:
        """Задає загальну кількість зупинок разом із центром."""
        self._n = n
        return self

    def spokes(self, n: int) -> Self:
        """Задає кількість радіальних маршрутів."""
        self._spokes = n
        return self

    def ring_routes(self, n: int) -> Self:
        """Задає кількість кільцевих маршрутів. Нуль залишає лише промені."""
        self._ring_routes = n
        return self

    def headway(self, minutes: int) -> Self:
        """Задає інтервал між рейсами одного напрямку у хвилинах."""
        self._headway = minutes
        return self

    def build(self) -> Network:
        """Будує зв'язну мережу або підіймає ValueError для несумісних параметрів."""
        if self._spokes < 1 or self._headway < 1 or self._ring_routes < 0:
            raise ValueError("Потрібні додатні кількість променів та інтервал і невід'ємні кільця.")
        rings, extra = divmod(self._n - 1, self._spokes)
        if rings < 1 or self._ring_routes > rings or (self._ring_routes and self._spokes < 2):
            raise ValueError(f"Неможлива схема: {self._n} зупинок, {self._spokes} променів, "
                             f"{self._ring_routes} кілець")

        network = Network()
        network.calendar.days["daily"] = set(range(7))
        center = Stop("C", "Центр", 50.4501, 30.5234)
        network.add_node(center)
        spacing = min(0.003, 0.30 / (rings + bool(extra)))
        for spoke in range(self._spokes):
            angle = tau * spoke / self._spokes
            stops = [center.stop_id]
            for level in range(1, rings + 1 + (spoke < extra)):
                stop_id = f"R{level}S{spoke}"
                radius = spacing * level
                network.add_node(Stop(stop_id, f"Зупинка {level}/{spoke + 1}",
                                      center.lat + radius * sin(angle),
                                      center.lon + radius * cos(angle)))
                stops.append(stop_id)
            self._add_line(network, f"spoke{spoke}", "bus", stops)

        for number in range(1, self._ring_routes + 1):
            level = rings * number // self._ring_routes
            stops = [f"R{level}S{spoke}" for spoke in range(self._spokes)]
            self._add_line(network, f"ring{level}", "tram", stops + stops[:1])
        return network

    def _add_line(self, network: Network, name: str, kind: str, stops: list[str]) -> None:
        route = Route(name, name, TransportFactory.get(kind), list(dict.fromkeys(stops)))
        network.add_route(route)
        for direction, sequence in enumerate((stops, stops[::-1])):
            for start in range(6 * 60, 22 * 60, self._headway):
                times = [(sid, start + i * self._step, start + i * self._step)
                         for i, sid in enumerate(sequence)]
                trip = Trip(f"{name}_{direction}_{start}", route, start, "daily", times, direction)
                network.add_trip(trip)
