"""Часово-просторова діаграма рейсів."""
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

from ..frames import NetworkFrames
from .base import BaseChart
from .style import SERIES_COLORS, _format_minutes_hhmm


class TimeSpaceChart(BaseChart):
    """
    Графік 3: Часово-просторова діаграма руху транспорту маршрутом.
    Вісь X — час доби, вісь Y — послідовні зупинки маршруту, лінії — окремі рейси.
    """
    def __init__(self, frames: NetworkFrames, route_id: str,
                 service_ids: set[str] | None = None, max_trips: int = 30, *,
                 weekday: int | None = None, direction: int | None = None) -> None:
        self.frames = frames
        self.route_id = route_id
        self.service_ids = service_ids
        self.max_trips = max_trips
        self.weekday = weekday
        self.direction = direction
        self.title = f"Часово-просторова діаграма маршруту {route_id}"
        self.xlabel = "Час доби, ГГ:ХХ"
        self.ylabel = "Зупинка маршруту"

    def _validate(self) -> None:
        if self.weekday is not None and self.weekday not in range(7):
            raise ValueError("День тижня має бути в діапазоні 0..6.")
        if self.direction is not None and self.direction not in (0, 1):
            raise ValueError("Напрямок має дорівнювати 0 або 1.")
        if self.frames.trips.empty or self.frames.stop_times.empty:
            raise ValueError("Немає даних про рейси для побудови часово-просторової діаграми.")
        if self.route_id not in set(self.frames.trips["route_id"]):
            raise ValueError(f"Маршрут '{self.route_id}' не знайдено в мережі.")

    def _prepare_data(self) -> pd.DataFrame:
        trips_df = self.frames.trips[self.frames.trips["route_id"] == self.route_id]
        if self.service_ids is not None:
            trips_df = trips_df[trips_df["service_id"].isin(self.service_ids)]
        network = self.frames.network
        if self.weekday is not None:
            trips_df = trips_df[trips_df["service_id"].map(
                lambda sid: network.calendar.is_active(sid, self.weekday)
            )]
        if self.direction is not None:
            trips_df = trips_df[trips_df["trip_id"].map(
                lambda tid: network.trips[tid].direction_id == self.direction
            )]
        if trips_df.empty:
            raise ValueError(f"Для маршруту '{self.route_id}' немає рейсів за вказаним фільтром.")
        # Виділяємо домінуючий напрямок (за першою зупинкою рейсу), щоб прямі й зворотні рейси не накладалися
        first_stops = self.frames.stop_times[self.frames.stop_times["seq"] == 0][["trip_id", "stop_id"]]
        trips_dir = trips_df.merge(first_stops, on="trip_id")
        if self.direction is None and not trips_dir.empty:
            main_origin = trips_dir["stop_id"].mode().iloc[0]
            trips_df = trips_dir[trips_dir["stop_id"] == main_origin].drop(columns=["stop_id"])
        # Сортуємо рейси за часом старту та обмежуємо кількість для читабельності
        trips_df = trips_df.sort_values("start_min").head(self.max_trips)
        # Оновлюємо заголовок реальною короткою назвою маршруту
        route_label = trips_df["route"].iloc[0]
        self.title = f"Часово-просторова діаграма: маршрут {route_label}"
        merged = (
            trips_df[["trip_id", "start_min"]]
            .merge(self.frames.stop_times, on="trip_id")
            .merge(self.frames.stops[["stop_id", "name"]], on="stop_id", how="left")
        )
        merged["name"] = merged["name"].fillna(merged["stop_id"])
        return merged.sort_values(["start_min", "trip_id", "seq"])

    def _draw(self, fig: Figure, ax, data: pd.DataFrame) -> None:
        # Кожен рейс малюємо окремою лінією; кольори циклічно з SERIES_COLORS
        for i, (_, trip_df) in enumerate(data.groupby("trip_id", sort=False)):
            color = SERIES_COLORS[i % len(SERIES_COLORS)]
            ax.plot(
                trip_df["dep_min"],
                trip_df["seq"],
                marker="o",
                markersize=3,
                linewidth=1.6,
                color=color,
                alpha=0.85,
            )

    def _finalize(self, fig: Figure, ax, data: pd.DataFrame) -> None:
        # Форматуємо вісь X як ГГ:ХХ
        ax.xaxis.set_major_formatter(FuncFormatter(_format_minutes_hhmm))
        # Підписуємо вісь Y назвами зупинок (якщо їх забагато — проріджуємо крок)
        stops_seq = data[["seq", "name"]].drop_duplicates("seq").sort_values("seq")
        step = max(1, len(stops_seq) // 15)
        ticks_df = stops_seq.iloc[::step]
        ax.set_yticks(ticks_df["seq"])
        ax.set_yticklabels(ticks_df["name"])
        fig.tight_layout()


def plot_time_space_diagram(frames: NetworkFrames, route_id: str,
                            service_ids: set[str] | None = None, max_trips: int = 30, *,
                            weekday: int | None = None, direction: int | None = None) -> Figure:
    """Графік 3: будує часово-просторову діаграму руху транспорту маршрутом."""
    return TimeSpaceChart(frames, route_id, service_ids=service_ids, max_trips=max_trips,
                          weekday=weekday, direction=direction).build()
