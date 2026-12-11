"""Порівняння сценаріїв роботи мережі."""
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass

import pandas as pd
from matplotlib.figure import Figure

from ..domain import Network, Route, Trip, network_from_dict, network_to_dict
from .charts.style import SERIES_COLORS, add_legend, new_axes
from .frames import NetworkFrames
from .pipeline import add_hour, headways


class Scenario(ABC):
    """Стратегія, що будує окремий варіант транспортної мережі."""

    name: str

    @abstractmethod
    def apply(self, network: Network) -> Network:
        """Повертає мережу сценарію без зміни вхідної мережі."""


@dataclass(frozen=True)
class DayScenario(Scenario):
    """Залишає лише рейси, активні у вибраний день тижня."""

    name: str
    weekday: int

    def apply(self, network: Network) -> Network:
        """Відновлює мережу й похідні індекси для відповідного дня."""
        if not 0 <= self.weekday <= 6:
            raise ValueError("День тижня має бути в діапазоні 0..6.")
        data = network_to_dict(network)
        data["trips"] = [trip for trip in data["trips"]
                         if network.calendar.is_active(trip["service"], self.weekday)]
        return network_from_dict(data)


@dataclass(frozen=True)
class ExtraRouteScenario(Scenario):
    """Додає маршрут і його рейси до незалежної копії мережі."""

    name: str
    route: Route
    trips: Iterable[Trip]

    def __post_init__(self) -> None:
        object.__setattr__(self, "trips", tuple(self.trips))

    def apply(self, network: Network) -> Network:
        """Копіює мережу й реєструє нові сутності через публічний API."""
        result = network.copy()
        route = deepcopy(self.route)
        result.add_route(route)
        for trip in self.trips:
            if trip.route.route_id != route.route_id:
                raise ValueError(f"Рейс {trip.trip_id} не належить маршруту {route.route_id}.")
            result.add_trip(Trip(trip.trip_id, route, trip.start_time, trip.service_id,
                                 trip.stop_times, trip.direction_id))
        return result


def compare_scenarios(network: Network, scenarios: Iterable[Scenario],
                      metrics: Mapping[str, Callable[[Network], float]]) -> pd.DataFrame:
    """Порівнює метрики мережі. Сценарії утворюють стовпці, метрики — рядки."""
    results = {}
    for scenario in scenarios:
        if scenario.name in results:
            raise ValueError(f"Повторна назва сценарію: {scenario.name}")
        variant = scenario.apply(network)
        results[scenario.name] = {name: metric(variant) for name, metric in metrics.items()}
    return pd.DataFrame(results, index=list(metrics))


def compare_service_scenarios(
    frames: NetworkFrames,
    weekday_services: set[str],
    weekend_services: set[str],
) -> pd.DataFrame:
    """
    Порівнює буденний та вихідний сценарії роботи мережі за ключовими метриками.

    :param frames: адаптер NetworkFrames із таблицями мережі
    :param weekday_services: множина service_id для буденного дня
    :param weekend_services: множина service_id для вихідного дня
    :return: DataFrame із показниками для кожного сценарію
    """
    scenarios = [
        ("Буденний день", weekday_services),
        ("Вихідний день", weekend_services),
    ]
    rows = []
    for label, sids in scenarios:
        if frames.trips.empty:
            sub = frames.trips
        else:
            sub = frames.trips[frames.trips["service_id"].isin(sids)]

        hw = headways(frames, service_ids=sids)
        if not sub.empty:
            by_hour = sub.pipe(add_hour).groupby("hour")["trip_id"].count()
            peak_hour = int(by_hour.idxmax())
            peak_trips = int(by_hour.max())
        else:
            peak_hour = 0
            peak_trips = 0

        avg_hw = round(sum(hw) / len(hw), 1) if hw else float("nan")
        med_hw = round(float(pd.Series(hw).median()), 1) if hw else float("nan")

        rows.append({
            "Сценарій": label,
            "Рейсів": int(len(sub)),
            "Маршрутів": int(sub["route_id"].nunique()) if not sub.empty else 0,
            "Середній інтервал (хв)": avg_hw,
            "Медіанний інтервал (хв)": med_hw,
            "Пікова година": f"{peak_hour:02d}:00",
            "Рейсів у пік": peak_trips,
        })

    return pd.DataFrame(rows)


def plot_scenario_hourly_comparison(
    frames: NetworkFrames,
    weekday_services: set[str],
    weekend_services: set[str],
) -> Figure:
    """
    Будує порівняльний графік кількості відправлень за годинами доби (будні vs вихідні).

    :param frames: адаптер NetworkFrames із таблицями мережі
    :param weekday_services: множина service_id для буденного дня
    :param weekend_services: множина service_id для вихідного дня
    :return: об'єкт Figure у стилі CityMove
    :raises ValueError: якщо для обох сценаріїв немає жодного рейсу
    """
    if frames.trips.empty:
        raise ValueError("Немає даних про рейси для порівняння сценаріїв.")

    wd = frames.trips[frames.trips["service_id"].isin(weekday_services)]
    we = frames.trips[frames.trips["service_id"].isin(weekend_services)]
    if wd.empty and we.empty:
        raise ValueError("Жоден зі сценаріїв не містить рейсів.")

    hours = list(range(24))
    wd_counts = (
        wd.pipe(add_hour).groupby("hour")["trip_id"].count().reindex(hours, fill_value=0)
    )
    we_counts = (
        we.pipe(add_hour).groupby("hour")["trip_id"].count().reindex(hours, fill_value=0)
    )

    fig, ax = new_axes(
        "Погодинна інтенсивність руху: будні vs вихідні",
        "Година доби, ГГ:00",
        "Кількість відправлень, рейсів/год",
    )
    ax.plot(
        hours, wd_counts.values, marker="o", linewidth=2.2,
        color=SERIES_COLORS[0], label="Буденний день",
    )
    ax.plot(
        hours, we_counts.values, marker="s", linewidth=2.2,
        color=SERIES_COLORS[1], label="Вихідний день",
    )
    ax.set_xticks(hours[::2])
    ax.set_xticklabels([f"{h:02d}:00" for h in hours[::2]])
    add_legend(ax)
    fig.tight_layout()
    return fig
