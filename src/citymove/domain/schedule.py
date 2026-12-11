"""Календар курсування і розклад відправлень для CityMove."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from heapq import merge
from operator import itemgetter
from typing import Iterator

from typing import TYPE_CHECKING
from .entities import Trip
from .errors import StopNotFoundError

if TYPE_CHECKING:
    from .network import Network

_MINUTES_PER_DAY = 24 * 60
_departure_minute = itemgetter(0)


class ServiceCalendar:
    """
    Дні курсування рейсів: service_id -> множина днів тижня (0 — понеділок, 6 — неділя).
    Невідомий service_id (мініфід, синтетика) вважається активним щодня.

    Атрибути:
        days (dict[str, set[int]]): Дні тижня, у які діє кожен service_id.
    """

    def __init__(self, days: dict[str, set[int]] | None = None) -> None:
        self.days = days or {}

    def is_active(self, service_id: str, weekday: int) -> bool:
        """Перевіряє, чи курсують рейси з цим service_id у заданий день тижня."""
        return weekday in self.days.get(service_id, range(7))

    def services_on(self, weekday: int) -> set[str]:
        """Повертає відомі календарю service_id, активні у вказаний день."""
        return {service_id for service_id, days in self.days.items() if weekday in days}

    @staticmethod
    def is_weekend(weekday: int) -> bool:
        """Повертає True для суботи (5) й неділі (6)."""
        return weekday in (5, 6)

    def __repr__(self) -> str:
        return f"ServiceCalendar(services={len(self.days)})"


class Schedule:
    """Розклад завантаженої мережі для табло відправлень та анімації.

    Час відраховується від опівночі заданого дня. Враховуються також нічні
    рейси попереднього дня. Після зміни рейсів або зупинок створи новий Schedule.
    """

    def __init__(self, network: Network, calendar: ServiceCalendar) -> None:
        """Один раз будує відсортований індекс відправлень за зупинками."""
        self.network = network
        self.calendar = calendar
        self.by_stop: dict[str, list[tuple[int, str]]] = {}
        for trip in network.trips.values():
            for stop_id, _, departure in trip.stop_times[:-1]:
                self.by_stop.setdefault(stop_id, []).append((departure, trip.trip_id))
        for departures in self.by_stop.values():
            departures.sort()

    def next_departure(self, stop_id: str, time: float, weekday: int) -> tuple[int, Trip] | None:
        """Повертає найближче (хвилина, рейс) від заданого часу або None.

        Невідома зупинка викликає StopNotFoundError, день поза 0..6 — ValueError.
        """
        return next(self._departures_between(stop_id, time, float("inf"), weekday), None)

    def departures(
        self, stop_id: str, start: float, end: float, weekday: int
    ) -> list[tuple[int, Trip]]:
        """Повертає пари (хвилина, рейс) у проміжку [start, end] за часом.

        Невідома зупинка викликає StopNotFoundError, день поза 0..6 — ValueError.
        """
        return list(self._departures_between(stop_id, start, end, weekday))

    def active_trips(self, time: float, weekday: int) -> list[Trip]:
        """Повертає рейси від першого відправлення до кінцевого прибуття включно.

        Для анімації можна передавати дробові хвилини. День поза 0..6 викликає ValueError.
        """
        service_days = self._service_days(weekday)
        active = []
        for trip in self.network.trips.values():
            if len(trip.stop_times) < 2:
                continue
            first_departure = trip.stop_times[0][2]
            last_arrival = trip.stop_times[-1][1]
            if any(first_departure <= time + offset <= last_arrival
                   and self.calendar.is_active(trip.service_id, day)
                   for day, offset in service_days):
                active.append(trip)
        return active

    @staticmethod
    def _service_days(weekday: int) -> tuple[tuple[int, int], tuple[int, int]]:
        if weekday not in range(7):
            raise ValueError("День тижня має бути в діапазоні 0..6.")
        return (weekday, 0), ((weekday - 1) % 7, _MINUTES_PER_DAY)

    def _departures_between(
        self, stop_id: str, start: float, end: float, weekday: int
    ) -> Iterator[tuple[int, Trip]]:
        if stop_id not in self.network:
            raise StopNotFoundError(stop_id)
        service_days = self._service_days(weekday)
        entries = self.by_stop.get(stop_id, [])

        def departures_for_day(day: int, offset: int) -> Iterator[tuple[int, Trip]]:
            first = bisect_left(entries, start + offset, key=_departure_minute)
            last = bisect_right(entries, end + offset, key=_departure_minute)
            for index in range(first, last):
                departure, trip_id = entries[index]
                trip = self.network.trips.get(trip_id)
                if trip is not None and self.calendar.is_active(trip.service_id, day):
                    yield departure - offset, trip

        return merge(*(departures_for_day(day, offset) for day, offset in service_days),
                     key=_departure_minute)
