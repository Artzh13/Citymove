"""Географічна теплокарта часу доїзду."""
import heapq

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from ...core import INF, build_graph, distance_matrix
from ...domain import Network, StopNotFoundError
from ..frames import NetworkFrames
from .base import BaseChart
from .style import PRIMARY_COLOR, TEXT_COLOR, _format_minutes_hhmm, add_legend


def travel_times_from_center(network: Network, center_stop_id: str, time_0: float = 480.0, penalty: float = 5.0,) -> pd.DataFrame:
    """
    Одним запуском Дейкстри обчислює мінімальний час доїзду (у хв) від center_stop_id
    до всіх інших зупинок мережі, починаючи з моменту часу time_0.
    Повертає DataFrame з колонками: stop_id, name, lat, lon, travel_min.
    """
    if penalty < 0:
        raise ValueError("Штраф за пересадку не може бути від'ємним.")
    stop_to_idx, M, graph = build_graph(network)
    if center_stop_id not in stop_to_idx:
        raise StopNotFoundError(center_stop_id)
    st = stop_to_idx[center_stop_id]
    # best[(stop_idx, trip_idx)] = мінімальна узагальнена вартість досягнення стану
    best: dict[tuple[int, int], float] = {(st, M): time_0}
    # min_arrival[stop_idx] = найранніший фактичний час прибуття на зупинку
    min_arrival: dict[int, float] = {st: time_0}
    queue: list[tuple[float, float, int, int]] = [(time_0, time_0, st, M)]
    while queue:
        cost, now, stop, trip = heapq.heappop(queue)
        if cost > best.get((stop, trip), INF):
            continue
        for dep_time, travel_time, trip_idx, nxt in graph[stop]:
            if dep_time < now or travel_time < 0:
                continue
            arrive = dep_time + travel_time
            is_transfer = trip != M and trip_idx != trip
            new_cost = cost + (arrive - now) + (penalty if is_transfer else 0.0)
            state = (nxt, trip_idx)
            if new_cost < best.get(state, INF):
                best[state] = new_cost
                if arrive < min_arrival.get(nxt, INF):
                    min_arrival[nxt] = arrive
                heapq.heappush(queue, (new_cost, arrive, nxt, trip_idx))
    idx_to_stop = list(stop_to_idx)
    rows = []
    for idx, sid in enumerate(idx_to_stop):
        stop_obj = network.stops[sid]
        arr = min_arrival.get(idx)
        rows.append({
            "stop_id": sid,
            "name": stop_obj.name,
            "lat": stop_obj.lat,
            "lon": stop_obj.lon,
            "travel_min": (arr - time_0) if arr is not None else float("nan"),
        })
    return pd.DataFrame(rows, columns=["stop_id", "name", "lat", "lon", "travel_min"])


class TravelTimeHeatmapChart(BaseChart):
    """
    Графік 4: Геопросторова теплокарта (Heatmap) часу доїзду від центру міста.
    """
    def __init__(self, frames: NetworkFrames, center_stop_id: str, time_0: float = 480.0,
                 penalty: float = 5.0, *, max_walk_m: float | None = None,
                 travel_minutes: pd.Series | None = None) -> None:
        self.frames = frames
        self.center_stop_id = center_stop_id
        self.time_0 = time_0
        self.penalty = penalty
        self.max_walk_m = max_walk_m
        self.travel_minutes = travel_minutes
        self.title = f"Теплокарта часу доїзду від зупинки ({_format_minutes_hhmm(time_0)})"
        self.xlabel = "Довгота, °"
        self.ylabel = "Широта, °"

    def _validate(self) -> None:
        if self.frames.stops.empty:
            raise ValueError("У мережі немає зупинок для побудови теплокарти.")
        if self.center_stop_id not in self.frames.network.stops:
            raise StopNotFoundError(self.center_stop_id)

    def _prepare_data(self) -> pd.DataFrame:
        network = self.frames.network
        center_name = network.stops[self.center_stop_id].name
        if self.travel_minutes is not None:
            self.title = f"Теплокарта від «{center_name}» без часу очікування"
            return self.frames.stops.assign(
                travel_min=self.frames.stops["stop_id"].map(self.travel_minutes)
            )
        if self.max_walk_m is not None:
            indices, distances = distance_matrix(network, max_walk_m=self.max_walk_m)
            row = distances[indices[self.center_stop_id]]
            self.title = f"Теплокарта від «{center_name}» без часу очікування"
            return pd.DataFrame([
                {"stop_id": sid, "name": stop.name, "lat": stop.lat, "lon": stop.lon,
                 "travel_min": row[indices[sid]]}
                for sid, stop in network.stops.items()
            ]).replace({"travel_min": {float("inf"): float("nan")}})
        df = travel_times_from_center(network, self.center_stop_id, time_0=self.time_0,
                                      penalty=self.penalty)
        self.title = f"Теплокарта часу доїзду від «{center_name}» (старт {_format_minutes_hhmm(self.time_0)})"
        return df

    def _draw(self, fig: Figure, ax, data: pd.DataFrame) -> None:
        unreachable = data[data["travel_min"].isna()]
        reachable = data[data["travel_min"].notna()]
        if reachable.empty:
            raise ValueError("Немає жодної досяжної зупинки для побудови теплокарти.")
        # Недосяжні зупинки показуємо нейтральним сірим тлом
        if not unreachable.empty:
            ax.scatter(
                unreachable["lon"],
                unreachable["lat"],
                color="#d8d6d0",
                s=18,
                alpha=0.6,
                label="Недосяжні зупинки",
            )
        # Колір клітинки відображає середній час до зупинок у межах цієї клітинки.
        lon_min, lon_max = data["lon"].min() - 1e-5, data["lon"].max() + 1e-5
        lat_min, lat_max = data["lat"].min() - 1e-5, data["lat"].max() + 1e-5
        cells = reachable.assign(
            lon_cell=pd.cut(reachable["lon"], np.linspace(lon_min, lon_max, 25)),
            lat_cell=pd.cut(reachable["lat"], np.linspace(lat_min, lat_max, 25)),
        )
        grid = cells.pivot_table(index="lat_cell", columns="lon_cell", values="travel_min",
                                 aggfunc="mean", observed=False, dropna=False)
        image = ax.imshow(grid, origin="lower", extent=(lon_min, lon_max, lat_min, lat_max),
                          cmap="YlOrRd", aspect="auto", interpolation="nearest")
        cbar = fig.colorbar(image, ax=ax)
        cbar.set_label("Час доїзду, хв", color=TEXT_COLOR)
        # Виділяємо центральну зупинку зірочкою
        center_row = data[data["stop_id"] == self.center_stop_id].iloc[0]
        ax.scatter(
            [center_row["lon"]],
            [center_row["lat"]],
            marker="*",
            s=220,
            color=PRIMARY_COLOR,
            edgecolors="#ffffff",
            linewidth=1.2,
            zorder=5,
            label=f"Старт: {center_row['name']}",
        )
    def _finalize(self, fig: Figure, ax, data: pd.DataFrame) -> None:
        add_legend(ax)
        fig.tight_layout()


def plot_travel_time_heatmap(frames: NetworkFrames, center_stop_id: str, time_0: float = 480.0,
                             penalty: float = 5.0, *, max_walk_m: float | None = None,
                             travel_minutes: pd.Series | None = None) -> Figure:
    """Графік 4: будує теплокарту часу доїзду від заданої центральної зупинки."""
    return TravelTimeHeatmapChart(frames, center_stop_id, time_0=time_0, penalty=penalty,
                                  max_walk_m=max_walk_m, travel_minutes=travel_minutes).build()
