"""Обчислення для звіту Демо 2 на реальному фіді."""

from statistics import median

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from ..core import LIMITS, active_trips, coverage_all, coverage_from, distance_matrix
from ..domain import Bus, Network, Route, Trip
from .charts.style import SERIES_COLORS, add_legend, new_axes
from .scenarios import ExtraRouteScenario
from .stats import route_headways


def nearest_stop(network: Network, center: tuple[float, float]) -> str:
    """Знаходить зупинку, найближчу до заданих координат центру."""
    if not network.stops:
        raise ValueError("Немає зупинок для вибору центру.")
    lat, lon = center
    lon_scale = np.cos(np.radians(lat))
    return min(network, key=lambda stop: (
        ((stop.lon - lon) * lon_scale) ** 2 + (stop.lat - lat) ** 2, stop.stop_id,
    )).stop_id


class AccessibilityReport:
    """Використовує одну статичну матрицю для теплокарти й зон досяжності."""

    def __init__(self, network: Network, center_id: str, *, weekday: int = 0,
                 max_walk_m: float = 400, walk_kmh: float = 4.5) -> None:
        if center_id not in network:
            raise ValueError(f"Центральна зупинка {center_id} відсутня.")
        self.network, self.center_id, self.weekday = network, center_id, weekday
        self.max_walk_m, self.walk_kmh = max_walk_m, walk_kmh
        self.indices, self.distances = distance_matrix(network, weekday, max_walk_m, walk_kmh)
        self.center = self.indices[center_id]
        self.minutes = pd.Series(self.distances[self.center], index=list(self.indices),
                                 name="travel_min").replace(np.inf, np.nan)

    def coverage_table(self) -> pd.DataFrame:
        """Повертає охоплення за 15/30/45 хв від центру та в середньому."""
        return 100 * pd.DataFrame({
            "Від центру, %": coverage_from(self.distances, self.center),
            "У середньому від зупинки, %": coverage_all(self.distances),
        }).rename_axis("Ліміт, хв")

    def plot_isochrones(self) -> Figure:
        """Показує на карті зупинки за групами часу доїзду."""
        center = self.network.stops[self.center_id]
        fig, ax = new_axes(f"Зони досяжності від «{center.name}»", "Довгота, °", "Широта, °")
        ranges = pd.cut(self.minutes, bins=[-1, *LIMITS, np.inf],
                        labels=["До 15 хв", "15–30 хв", "30–45 хв", "Понад 45 хв"])
        for label, color in zip(ranges.cat.categories, SERIES_COLORS):
            stops = [self.network.stops[sid] for sid in ranges.index[ranges == label]]
            if stops:
                ax.scatter([stop.lon for stop in stops], [stop.lat for stop in stops],
                           color=color, s=12, label=label)
        ax.scatter(center.lon, center.lat, color="black", marker="*", s=100, label="Старт")
        add_legend(ax)
        fig.tight_layout()
        return fig

    def metrics(self) -> dict[str, float]:
        """Збирає показники для порівняння варіантів мережі."""
        trips = active_trips(self.network, self.weekday)
        intervals = route_headways(trips)
        return {
            "Рейсів": len(trips),
            "Медіанний інтервал, хв": median(intervals) if intervals else np.nan,
            "Охоплення від центру за 30 хв, %":
                100 * coverage_from(self.distances, self.center, (30,))[30],
            "Середній час до досяжних зупинок, хв": float(
                self.minutes.drop(index=self.center_id).mean()
            ),
        }

    def compare_extra_route(self) -> pd.DataFrame:
        """Порівнює мережу із симульованим рейсом до віддаленої зупинки й назад."""
        reachable = self.minutes.drop(index=self.center_id).dropna()
        if reachable.empty:
            raise ValueError("Немає досяжної зупинки для демонстраційного маршруту.")
        target = reachable.idxmax()
        route_id = "demo-extra"
        while route_id in self.network.routes or any(
            f"{route_id}-{direction}" in self.network.trips for direction in (0, 1)
        ):
            route_id += "-1"
        route = Route(route_id, "Демо", Bus(), [self.center_id, target])
        trips = (
            Trip(f"{route_id}-0", route, 480, route_id,
                 [(self.center_id, 480, 480), (target, 500, 500)]),
            Trip(f"{route_id}-1", route, 510, route_id,
                 [(target, 510, 510), (self.center_id, 530, 530)], direction_id=1),
        )
        variant = ExtraRouteScenario("Після", route, trips).apply(self.network)
        after = AccessibilityReport(variant, self.center_id, weekday=self.weekday,
                                    max_walk_m=self.max_walk_m, walk_kmh=self.walk_kmh)
        result = pd.DataFrame({"До": self.metrics(), "Після": after.metrics()})
        return result.rename_axis(
            f"Умовний маршрут: {self.network.stops[self.center_id].name} — "
            f"{self.network.stops[target].name} (20 хв в один бік)"
        )
