"""Годинник симуляції та інтерполяція позицій транспорту."""
import math
from collections.abc import Iterator

from ..domain import Network, Schedule, Stop, Trip
from ..service import CityMoveService
from .state import Observable


def compute_trip_position(
    trip: Trip,
    sim_time: float,
    stops: dict[str, Stop],
) -> tuple[float, float] | None:
    """
    Обчислює географічні координати (lon, lat) транспортної одиниці на рейсі
    у момент часу sim_time за допомогою лінійної інтерполяції між зупинками.

    :param trip: об'єкт рейсу з розкладом stop_times.
    :param sim_time: поточний час симуляції у хвилинах від опівночі.
    :param stops: словник зупинок мережі {stop_id: Stop}.
    :return: кортеж (lon, lat) або None, якщо рейс неактивний чи має < 2 зупинок.
    """
    schedule = trip.stop_times
    if len(schedule) < 2:
        return None

    start_dep = schedule[0][2]
    end_arr = schedule[-1][1]
    if sim_time < start_dep or sim_time > end_arr:
        return None

    for idx, (stop_id, arr_min, dep_min) in enumerate(schedule):
        if arr_min <= sim_time <= dep_min:
            stop = stops.get(stop_id)
            return (stop.lon, stop.lat) if stop else None

        if idx < len(schedule) - 1:
            next_id, next_arr, _ = schedule[idx + 1]
            if dep_min <= sim_time <= next_arr:
                s1 = stops.get(stop_id)
                s2 = stops.get(next_id)
                if not s1 or not s2:
                    return None
                span = next_arr - dep_min
                if span <= 0:
                    return (s2.lon, s2.lat)
                ratio = (sim_time - dep_min) / span
                lon = s1.lon + (s2.lon - s1.lon) * ratio
                lat = s1.lat + (s2.lat - s1.lat) * ratio
                return (lon, lat)

    return None


class Paused:
    """Стан призупиненої симуляції, у якому час не змінюється."""

    label = "▶ Пуск"

    def toggle(self, clock) -> None:
        """Переводить годинник симуляції у стан відтворення."""
        clock.state = Playing()

    def tick(self, clock, dt: float) -> None:
        """Залишає час симуляції незмінним під час паузи."""
        pass


class Playing:
    """Стан активної симуляції, у якому час поступово збільшується."""

    label = "⏸ Пауза"

    def toggle(self, clock) -> None:
        """Переводить годинник симуляції у стан паузи."""
        clock.state = Paused()

    def tick(self, clock, dt: float) -> None:
        """
        Збільшує час симуляції з урахуванням швидкості.

        clock — годинник симуляції.
        dt — тривалість одного кроку в секундах.
        """
        clock.set_time(clock.time + clock.speed * dt)


class SimulationClock(Observable):
    """
    Керує часом, швидкістю та станом симуляції руху транспорту.

    Використовує патерн State для перемикання між відтворенням
    і паузою та Observer для сповіщення підписників.
    """

    def __init__(self, root, start: float = 480,
                 speed: float = 1.0,
                 period_ms: int = 100,
                 weekday: int = 0):
        """
        Ініціалізує годинник симуляції.

        root — об'єкт Tkinter для планування оновлень.
        start — початковий час у хвилинах від початку доби.
        speed — хвилини симуляції за одну реальну секунду.
        period_ms — інтервал оновлення в мілісекундах.
        weekday — день тижня (0 — понеділок, 6 — неділя).
        """
        super().__init__()

        self.root = root
        self.time = start
        self.period = period_ms
        self.weekday = weekday
        self.state = Paused()
        self.job = None

        self.set_speed(speed)

    def set_time(self, time: float) -> None:
        """
        Встановлює поточний час симуляції.

        При переході через північ змінює день тижня.
        Сповіщає підписників про оновлення часу.
        """
        days, self.time = divmod(float(time), 1440)
        self.weekday = (self.weekday + int(days)) % 7

        self.notify("tick", self.time)

    def set_speed(self, speed: float) -> None:
        """
        Встановлює швидкість симуляції.

        Викликає ValueError, якщо швидкість недодатна
        або нескінченна.
        """
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError("Некоректна швидкість")

        self.speed = float(speed)

    def toggle(self) -> None:
        """
        Перемикає симуляцію між відтворенням і паузою.

        Запускає або скасовує таймер та сповіщає
        підписників про зміну стану.
        """
        self.state.toggle(self)

        if isinstance(self.state, Playing):
            self.job = self.root.after(
                self.period, self._loop
            )

        elif self.job is not None:
            self.root.after_cancel(self.job)
            self.job = None

        self.notify("state", self.state)

    def _loop(self) -> None:
        """
        Виконує один крок симуляції.

        Оновлює час відповідно до поточного стану
        та планує наступний крок через after().
        """
        self.job = None

        self.state.tick(self, self.period / 1000)

        if isinstance(self.state, Playing) and self.job is None:
            self.job = self.root.after(
                self.period, self._loop
            )


def positions_at(service: CityMoveService | Network, time: float, weekday: int
                 ) -> Iterator[tuple[Trip, tuple[float, float]]]:
    """
    Визначає координати активних рейсів у заданий момент часу.

    Враховує рейси поточного дня та нічні рейси,
    які розпочалися попереднього дня.

    :param service: транспортна мережа.
    :param time: час у хвилинах від початку доби.
    :param weekday: день тижня (0 — понеділок, 6 — неділя).
    :return: генератор пар (рейс, координати).
    """
    if isinstance(service, CityMoveService):
        network = service.network
        active_trips = service.active_trips(time, weekday)
    else:
        network = service
        active_trips = Schedule(network, network.calendar).active_trips(time, weekday)

    for trip in active_trips:
        position = None

        # Перевіряємо рейси поточного дня
        if network.calendar.is_active(trip.service_id, weekday):
            position = compute_trip_position(
                trip, time, network.stops
            )

        # Перевіряємо нічні рейси попереднього дня
        if position is None:
            previous_day = (weekday - 1) % 7

            if network.calendar.is_active(trip.service_id, previous_day):
                position = compute_trip_position(
                    trip, time + 1440, network.stops
                )

        if position is not None:
            yield trip, position
