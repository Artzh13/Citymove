import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
from .domain import Stop, Trip, Route, StopNotFoundError, Bus, Network

import heapq
from abc import ABC, abstractmethod
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from .core import INF, build_graph, distance_matrix

#===========================================================================================================================
def stop_info_table(stop: Stop, routes: list[str] = None) -> str:
    """Генерує та повертає текстову картку зупинки"""
    border = '=' * 73
    routes_list = routes if routes else []
    routes_str = ", ".join(routes_list) if routes_list else "(Маршрутів немає)"
    lines = [
        border,
        f"{'ІНФОРМАЦІЯ ПРО ЗУПИНКУ':^70}",
        border,
        f"| {'Назва:':<20}{stop.name:<50} |",
        f"| {'ID:':<20}{stop.stop_id:<50} |",
        f"| {'Координати:':<20}{stop.lat:.4f}, {stop.lon:.4f}{' ' * 34} |",
        f"| {'Маршрути:':<20}{routes_str:<50} |",
        border
    ]
    return "\n".join(lines)
#===========================================================================================================================
def print_stop_info(stop: Stop, routes: list[str] = None) -> None:
    """Одразу виводить текстову картку зупинки в консоль"""
    print(stop_info_table(stop, routes))
#===========================================================================================================================





#===========================================================================================================================
def departure_board_table(stop_query: str, trips: list) -> str:
    """
    Генерує та повертає текстове табло відправлень для конкретної зупинки (за stop_id або назвою).
    Використовує фактичний час відправлення з конкретної зупинки (якщо наявний у stop_times).
    """
    width = 78
    border = "=" * width
    header = f" ТАБЛО ВІДПРАВЛЕНЬ: {stop_query.upper()} "

    def matches_stop(s: str) -> bool:
        return s.lower() == stop_query.lower()

    # чи існує передана зупинка у переданих маршрутах або рейсах
    stop_exists = any(
        any(matches_stop(s) for s in trip.route.stops) or
        any(matches_stop(st[0]) for st in trip.stop_times)
        for trip in trips
    )

    if not stop_exists:
        raise StopNotFoundError(stop_query)

    matching_trips = []
    for trip in trips:
        st_match = next((st for st in trip.stop_times if matches_stop(st[0])), None)
        if st_match is not None:
            dep_min = st_match[2]
            dest = trip.stop_times[-1][0] if trip.stop_times else (trip.route.stops[-1] if trip.route.stops else "Невідомо")
            matching_trips.append((dep_min, trip, dest))
        elif any(matches_stop(s) for s in trip.route.stops):
            dest = trip.route.stops[-1] if trip.route.stops else "Невідомо"
            matching_trips.append((trip.start_time, trip, dest))

    # Сортуємо за часом відправлення саме з цієї зупинки
    matching_trips.sort(key=lambda item: item[0])

    lines = [
        border,
        f"{header:^{width}}",
        border,
        f"| {'Час':^10} | {'Маршрут':^10} | {'Тип':^12} | {'Кінцева (ID)':^32} |",
        "-" * width
    ]

    if not matching_trips:
        lines.append(f"| {'Рейсів на сьогодні більше немає':^{width - 4}} |")
    else:
        for dep_min, trip, dest_str in matching_trips:
            hours = (dep_min // 60) % 24
            minutes = dep_min % 60
            time_str = f"{hours:02d}:{minutes:02d}:00"

            route_str = trip.route.short_name
            type_str = trip.route.transport.name()

            if len(dest_str) > 30:
                dest_str = dest_str[:27] + "..."

            lines.append(
                f"| {time_str:^10} | {route_str:^10} | {type_str:^12} | {dest_str:<32} |"
            )

    lines.append(border)
    return "\n".join(lines)
#===========================================================================================================================
def print_departures_board(stop_name: str, trips: list) -> None:
    """Одразу виводить текстове табло відправлень для конкретної зупинки в консоль"""
    print(departure_board_table(stop_name, trips))

# Зворотна сумісність для старої назви з помилкою з тижня 1
print_depatrures_board = print_departures_board

#===========================================================================================================================





#===========================================================================================================================
# ЄДИНИЙ СТИЛЬ ГРАФІКІВ CityMove — шаблон для команди.
# Новий графік будуємо через new_axes(...), колір однієї серії — PRIMARY_COLOR, кількох — SERIES_COLORS по порядку,
# легенду додаємо через add_legend(ax).
SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
PRIMARY_COLOR, BACKGROUND, TEXT_COLOR, GRID_COLOR = SERIES_COLORS[0], "#fcfcfb", "#52514e", "#e4e3df"

CITYMOVE_STYLE = {
    "figure.figsize": (10, 6), "figure.facecolor": BACKGROUND, "axes.facecolor": BACKGROUND,
    "axes.titlesize": 15, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.labelcolor": TEXT_COLOR, "axes.edgecolor": GRID_COLOR, "axes.grid": True, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "axes.prop_cycle": plt.cycler(color=SERIES_COLORS),
    "grid.color": GRID_COLOR, "xtick.color": TEXT_COLOR, "ytick.color": TEXT_COLOR, "legend.frameon": False,
}
#===========================================================================================================================
def new_axes(title: str, xlabel: str = "", ylabel: str = ""):
    """Створює порожній графік у стилі CityMove та повертає (fig, ax)"""
    with plt.rc_context(CITYMOVE_STYLE):
        fig, ax = plt.subplots()
        ax.set(title=title, xlabel=xlabel, ylabel=ylabel)
    return fig, ax
#===========================================================================================================================
def add_legend(ax, **kwargs):
    """Додає легенду в стилі CityMove (стиль з new_axes діє лише під час створення осей, тому легенду оформлюємо тут)"""
    return ax.legend(**{"frameon": False, "labelcolor": TEXT_COLOR, **kwargs})
#===========================================================================================================================





#===========================================================================================================================
def route_headways(trips: list[Trip], service_ids: set[str] = None, max_gap: int = 120) -> list[int]:
    """
    Інтервали руху (хв) між сусідніми рейсами одного маршруту в одному напрямку (за першою зупинкою).
    service_ids — брати лише ці рейси (напр. будні з calendar.txt); інтервали > max_gap (ніч) відкидаються.
    """
    departures: dict[tuple[str, str], list[int]] = {}
    for trip in trips:
        if service_ids is None or trip.service_id in service_ids:
            key = (trip.route.route_id, trip.stop_times[0][0] if trip.stop_times else "")
            departures.setdefault(key, []).append(trip.start_time)
    gaps = []
    for times in departures.values():
        times.sort()
        gaps += [b - a for a, b in zip(times, times[1:]) if 0 < b - a <= max_gap]
    return gaps
#===========================================================================================================================
def plot_headway_histogram(headways: list[int], bin_size: int = 5) -> Figure:
    """Графік 1: гістограма розподілу інтервалів руху (обгортка над HeadwayHistogramChart)"""
    return HeadwayHistogramChart(headways, bin_size).build()
#===========================================================================================================================





#===========================================================================================================================
def busiest_stops(network: Network, top: int = 10) -> list[tuple[str, int]]:
    """
    Top-N зупинок за кількістю з'єднань (ребер network.edges); платформи з однаковою назвою сумуються.
    Лапки в назвах ігноруються, бо у фіді одна зупинка буває записана як «ст.м. Лісова» і «ст.м. "Лісова"».
    """
    counts: dict[str, int] = {}
    for stop_id, edges in network.edges.items():
        name = network.stops[stop_id].name if stop_id in network.stops else stop_id
        name = " ".join(name.translate(str.maketrans("", "", '"«»')).split())
        counts[name] = counts.get(name, 0) + len(edges)
    return sorted(counts.items(), key=lambda item: item[1], reverse=True)[:top]
#===========================================================================================================================
def plot_busiest_stops(stops: list[tuple[str, int]]) -> Figure:
    """Графік 2: стовпчикова діаграма Top-N найзавантаженіших зупинок (обгортка над BusiestStopsChart)"""
    return BusiestStopsChart(stops).build()
#===========================================================================================================================




#===========================================================================================================================
def calculate_route_intervals(trips: list[Trip], route_id: str) -> list[int]:
    """Допоміжна функція для розрахунку інтервалів (у хвилинах) між рейсами одного маршруту."""
    route_trips = [t for t in trips if t.route.route_id == route_id]
    route_trips.sort(key=lambda t: t.start_time)

    intervals = []
    for i in range(1, len(route_trips)):
        intervals.append(route_trips[i].start_time - route_trips[i-1].start_time)
    return intervals

#===========================================================================================================================
def route_intervals_table(route_id: str, trips: list[Trip]) -> str:
    """Генерує текстову таблицю інтервалів руху для заданого маршруту."""
    intervals = calculate_route_intervals(trips, route_id)
    
    route_name = next((t.route.short_name for t in trips if t.route.route_id == route_id), route_id)
    width = 60
    border = "=" * width
    lines = [
        border,
        f" ІНТЕРВАЛИ РУХУ: МАРШРУТ {route_name} ".center(width),
        border
    ]

    if not intervals:
        lines.append(f"| {'Недостатньо рейсів для розрахунку інтервалів':^{width-4}} |")
    else:
        lines.append(f"| {'Кількість рейсів:':<30} {len(intervals) + 1:<23} |")
        lines.append(f"| {'Мінімальний інтервал:':<30} {min(intervals):<20} хв |")
        lines.append(f"| {'Максимальний інтервал:':<30} {max(intervals):<20} хв |")
        lines.append(f"| {'Середній інтервал:':<30} {sum(intervals)/len(intervals):<20.1f} хв |")

    lines.append(border)
    return "\n".join(lines)

#===========================================================================================================================
def print_route_intervals(route_id: str, trips: list[Trip]) -> None:
    """Одразу виводить текстову таблицю інтервалів у консоль."""
    print(route_intervals_table(route_id, trips))

#===========================================================================================================================
def console_report_table(network: Network) -> str:
    """Генерує текстовий підсумковий звіт по транспортній мережі."""
    border = "=" * 50
    transport_types = sorted(set(r.transport.name() for r in network.routes.values()))
    types_str = ", ".join(transport_types) if transport_types else "(Немає даних)"
    lines = [
        border,
        f"{'ПІДСУМКОВИЙ ЗВІТ ПО ТРАНСПОРТНІЙ МЕРЕЖІ':^50}",
        border,
        f"Кількість зупинок:  {len(network.stops)}",
        f"Кількість маршрутів: {len(network.routes)}",
        f"Кількість рейсів:   {len(network.trips)}",
        f"Види транспорту:    {types_str}",
        border,
    ]
    return "\n".join(lines)


def generate_console_report(network: Network) -> str:
    """Оформлення консольного підсумкового звіту за завантаженим фідом для Демонстрації 1."""
    report = console_report_table(network)
    print(report)
    return report

#===========================================================================================================================
def route_summary_table(route: Route, trips: list[Trip]) -> str:
    """Генерує текстову аналітичну картку для окремого маршруту."""
    route_trips = [t for t in trips if t.route.route_id == route.route_id]
    route_trips.sort(key=lambda t: t.start_time)
    
    border = "=" * 65
    width = 65
    header = f" КАРТКА МАРШРУТУ {route.short_name} [{route.transport.name()}] "
    
    lines = [
        border,
        f"{header:^{width}}",
        border,
        f"| {'ID маршруту:':<25} {route.route_id:<35} |",
        f"| {'Тип транспорту:':<25} {route.transport.name():<35} |",
        f"| {'Кількість зупинок:':<25} {len(route.stops):<35} |",
        f"| {'Кількість рейсів:':<25} {len(route_trips):<35} |",
    ]
    
    if route_trips:
        first_dep = f"{route_trips[0].start_time // 60:02d}:{route_trips[0].start_time % 60:02d}"
        last_dep = f"{route_trips[-1].start_time // 60:02d}:{route_trips[-1].start_time % 60:02d}"
        intervals = [b.start_time - a.start_time for a, b in zip(route_trips, route_trips[1:])]
        avg_int = f"{sum(intervals) / len(intervals):.1f} хв" if intervals else "—"
        lines.append(f"| {'Перший рейс:':<25} {first_dep:<35} |")
        lines.append(f"| {'Останній рейс:':<25} {last_dep:<35} |")
        lines.append(f"| {'Середній інтервал:':<25} {avg_int:<35} |")
    else:
        lines.append(f"| {'Рейси:':<25} {'(немає даних про рейси)':<35} |")
        
    lines.append(border)
    return "\n".join(lines)


def print_route_summary(route: Route, trips: list[Trip]) -> None:
    """Одразу виводить аналітичну картку маршруту в консоль."""
    print(route_summary_table(route, trips))



#===========================================================================================================================
# PANDAS-КОНВЕЄР ТА АДАПТЕР
#===========================================================================================================================

class NetworkFrames:
    """
    Адаптер (Adapter pattern): перетворює доменну модель Network на узгоджений набір DataFrame-ів Pandas.
    Забезпечує високу швидкість обробки даних за допомогою векторизованих агрегацій.
    """
    def __init__(self, network: Network) -> None:
        self.network = network

        # 1. trips DataFrame
        trip_rows = []
        for t in network.trips.values():
            trip_rows.append({
                "trip_id": t.trip_id,
                "route_id": t.route.route_id,
                "route": t.route.short_name,
                "transport": t.route.transport.name(),
                "service_id": t.service_id,
                "start_min": t.start_time,
            })
        self.trips = pd.DataFrame(trip_rows, columns=[
            "trip_id", "route_id", "route", "transport", "service_id", "start_min"
        ])

        # 2. stop_times DataFrame
        st_rows = []
        for t in network.trips.values():
            for seq, (stop_id, arr_min, dep_min) in enumerate(t.stop_times):
                st_rows.append({
                    "trip_id": t.trip_id,
                    "seq": seq,
                    "stop_id": stop_id,
                    "arr_min": arr_min,
                    "dep_min": dep_min,
                })
        self.stop_times = pd.DataFrame(st_rows, columns=[
            "trip_id", "seq", "stop_id", "arr_min", "dep_min"
        ])

        # 3. stops DataFrame
        stop_rows = []
        for s in network.stops.values():
            stop_rows.append({
                "stop_id": s.stop_id,
                "name": s.name,
                "lat": s.lat,
                "lon": s.lon,
            })
        self.stops = pd.DataFrame(stop_rows, columns=[
            "stop_id", "name", "lat", "lon"
        ])

        # 4. calendar DataFrame: service_id, weekday (0..6)
        cal_rows = []
        calendar_obj = getattr(network, "calendar", None)
        if hasattr(calendar_obj, "is_active"):
            # ServiceCalendar: service_id, якого немає в calendar.txt, діє щодня
            unique_services = set(self.trips["service_id"]) if not self.trips.empty else set()
            for s_id in unique_services:
                for d in range(7):
                    if calendar_obj.is_active(s_id, d):
                        cal_rows.append({"service_id": s_id, "weekday": d})
        elif isinstance(calendar_obj, dict):
            for s_id, days in calendar_obj.items():
                for d in days:
                    cal_rows.append({"service_id": s_id, "weekday": int(d)})
        else:
            unique_services = set(self.trips["service_id"]) if not self.trips.empty else set()
            for s_id in unique_services:
                for d in range(7):
                    cal_rows.append({"service_id": s_id, "weekday": d})

        self.calendar = pd.DataFrame(cal_rows, columns=["service_id", "weekday"])


def add_hour(df: pd.DataFrame, col: str = "start_min") -> pd.DataFrame:
    """Додає колонку 'hour' (година доби 0..23) з урахуванням рейсів після опівночі."""
    if df.empty or col not in df.columns:
        return df.assign(hour=pd.Series(dtype=int))
    return df.assign(hour=(df[col] // 60) % 24)


def trips_by_route_hour(frames: NetworkFrames) -> pd.DataFrame:
    """Зведена таблиця (pivot_table) кількості рейсів за зрізом (transport, route) x hour."""
    if frames.trips.empty:
        return pd.DataFrame()
    return (
        frames.trips.pipe(add_hour)
        .pivot_table(
            index=["transport", "route"],
            columns="hour",
            values="trip_id",
            aggfunc="count",
            fill_value=0,
            observed=False,
        )
    )


def trips_by_weekday_hour(frames: NetworkFrames) -> pd.DataFrame:
    """Зведена таблиця (pivot_table) кількості рейсів за зрізом weekday x hour."""
    if frames.trips.empty or frames.calendar.empty:
        return pd.DataFrame()
    merged = frames.trips.merge(frames.calendar, on="service_id")
    if merged.empty:
        return pd.DataFrame()
    return (
        merged.pipe(add_hour)
        .pivot_table(
            index="weekday",
            columns="hour",
            values="trip_id",
            aggfunc="count",
            fill_value=0,
            observed=False,
        )
    )


def headways(frames: NetworkFrames, service_ids: set[str] | None = None, max_gap: int = 120) -> list[int]:
    """Розраховує інтервали руху (хв) між сусідніми рейсами одного маршруту через pandas groupby + diff."""
    if frames.trips.empty or frames.stop_times.empty:
        return []

    first_stops = frames.stop_times[frames.stop_times["seq"] == 0][["trip_id", "stop_id"]]
    merged = frames.trips.merge(first_stops, on="trip_id")

    if service_ids is not None:
        merged = merged[merged["service_id"].isin(service_ids)]

    if merged.empty:
        return []

    sorted_df = merged.sort_values(["route_id", "stop_id", "start_min"])
    diffs = sorted_df.groupby(["route_id", "stop_id"])["start_min"].diff()

    valid_gaps = diffs[(diffs > 0) & (diffs <= max_gap)].dropna().astype(int).tolist()
    return valid_gaps


#===========================================================================================================================
#===========================================================================================================================
class BaseChart(ABC):
    """
    Абстрактний базовий клас для побудови графіків у єдиному стилі.
    Реалізує патерн Template Method через метод build().
    """
    title: str = ""
    xlabel: str = ""
    ylabel: str = ""
    def build(self) -> Figure:
        """Шаблонний метод: фіксує порядок кроків побудови будь-якого графіка."""
        self._validate()
        data = self._prepare_data()
        fig, ax = new_axes(self.title, self.xlabel, self.ylabel)
        self._draw(fig, ax, data)
        self._finalize(fig, ax, data)
        return fig
    @abstractmethod
    def _validate(self) -> None:
        """Перевіряє вхідні параметри та наявність даних."""
    @abstractmethod
    def _prepare_data(self) -> pd.DataFrame:
        """Готує DataFrame для відмальовки."""
    @abstractmethod
    def _draw(self, fig: Figure, ax, data: pd.DataFrame) -> None:
        """Малює графік на переданих осях ax."""
    def _finalize(self, fig: Figure, ax, data: pd.DataFrame) -> None:
        """Спільне фінальне оформлення (може бути перевизначене в підкласах)."""
        fig.tight_layout()

#===========================================================================================================================
def _format_minutes_hhmm(minutes: float, _pos: int = 0) -> str:
    """Форматує хвилини від опівночі у вигляд ГГ:ХХ для підписів осі часу."""
    total = int(round(minutes))
    hours = (total // 60) % 24
    mins = total % 60
    return f"{hours:02d}:{mins:02d}"

#===========================================================================================================================
class TimeSpaceChart(BaseChart):
    """
    Графік 3: Часово-просторова діаграма руху транспорту маршрутом.
    Вісь X — час доби, вісь Y — послідовні зупинки маршруту, лінії — окремі рейси.
    """
    def __init__(self, frames: NetworkFrames, route_id: str, service_ids: set[str] | None = None, max_trips: int = 30,) -> None:
        self.frames = frames
        self.route_id = route_id
        self.service_ids = service_ids
        self.max_trips = max_trips
        self.title = f"Часово-просторова діаграма маршруту {route_id}"
        self.xlabel = "Час доби, ГГ:ХХ"
        self.ylabel = "Зупинка маршруту"

    def _validate(self) -> None:
        if self.frames.trips.empty or self.frames.stop_times.empty:
            raise ValueError("Немає даних про рейси для побудови часово-просторової діаграми.")
        if self.route_id not in set(self.frames.trips["route_id"]):
            raise ValueError(f"Маршрут '{self.route_id}' не знайдено в мережі.")
        
    def _prepare_data(self) -> pd.DataFrame:
        trips_df = self.frames.trips[self.frames.trips["route_id"] == self.route_id]
        if self.service_ids is not None:
            trips_df = trips_df[trips_df["service_id"].isin(self.service_ids)]
        if trips_df.empty:
            raise ValueError(f"Для маршруту '{self.route_id}' немає рейсів за вказаним фільтром.")
        # Виділяємо домінуючий напрямок (за першою зупинкою рейсу), щоб прямі й зворотні рейси не накладалися
        first_stops = self.frames.stop_times[self.frames.stop_times["seq"] == 0][["trip_id", "stop_id"]]
        trips_dir = trips_df.merge(first_stops, on="trip_id")
        if not trips_dir.empty:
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

#===========================================================================================================================
class HeadwayHistogramChart(BaseChart):
    """Графік 1: гістограма розподілу інтервалів руху."""
    title, xlabel, ylabel = "Розподіл інтервалів руху", "Інтервал між рейсами, хв", "Кількість інтервалів, шт"

    def __init__(self, values: list[int], bin_size: int = 5) -> None:
        self.values = values
        self.bin_size = bin_size

    def _validate(self) -> None:
        if not self.values:
            raise ValueError("Немає інтервалів для побудови гістограми")

    def _prepare_data(self) -> list[int]:
        return self.values

    def _draw(self, fig: Figure, ax, data: list[int]) -> None:
        ax.hist(data, bins=range(0, max(data) + self.bin_size, self.bin_size), color=PRIMARY_COLOR,
                edgecolor=BACKGROUND, linewidth=2)

#===========================================================================================================================
class BusiestStopsChart(BaseChart):
    """Графік 2: стовпчикова діаграма Top-N найзавантаженіших зупинок (найбільша — зверху)."""
    xlabel = "Кількість з'єднань, шт"

    def __init__(self, stops: list[tuple[str, int]]) -> None:
        self.stops = stops
        self.title = f"Top-{len(stops)} найзавантаженіших зупинок"

    def _validate(self) -> None:
        if not self.stops:
            raise ValueError("Немає зупинок для побудови діаграми")

    def _prepare_data(self) -> list[tuple[str, int]]:
        return self.stops[::-1]

    def _draw(self, fig: Figure, ax, data: list[tuple[str, int]]) -> None:
        bars = ax.barh([name for name, _ in data], [count for _, count in data], color=PRIMARY_COLOR)
        ax.bar_label(bars, padding=4)
        ax.grid(axis="y", visible=False)

#===========================================================================================================================
def plot_time_space_diagram(frames: NetworkFrames, route_id: str, service_ids: set[str] | None = None, max_trips: int = 30,) -> Figure:
    """Графік 3: будує часово-просторову діаграму руху транспорту маршрутом."""
    return TimeSpaceChart(frames, route_id, service_ids=service_ids, max_trips=max_trips).build()

#===========================================================================================================================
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

#===========================================================================================================================
class TravelTimeHeatmapChart(BaseChart):
    """
    Графік 4: Геопросторова теплокарта (Heatmap) часу доїзду від центру міста.
    """
    def __init__(self, frames: NetworkFrames, center_stop_id: str, time_0: float = 480.0,
                 penalty: float = 5.0, *, max_walk_m: float | None = None) -> None:
        self.frames = frames
        self.center_stop_id = center_stop_id
        self.time_0 = time_0
        self.penalty = penalty
        self.max_walk_m = max_walk_m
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
        # Досяжні зупинки забарвлюємо відповідно до часу доїзду
        point_size = 22 if len(reachable) > 200 else 90
        sc = ax.scatter(
            reachable["lon"],
            reachable["lat"],
            c=reachable["travel_min"],
            cmap="YlOrRd",
            s=point_size,
            alpha=0.85,
            edgecolors="none",
        )
        cbar = fig.colorbar(sc, ax=ax)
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

#===========================================================================================================================
def plot_travel_time_heatmap(frames: NetworkFrames, center_stop_id: str, time_0: float = 480.0,
                             penalty: float = 5.0, *, max_walk_m: float | None = None) -> Figure:
    """Графік 4: будує теплокарту часу доїзду від заданої центральної зупинки."""
    return TravelTimeHeatmapChart(frames, center_stop_id, time_0=time_0, penalty=penalty,
                                  max_walk_m=max_walk_m).build()

#===========================================================================================================================

#===========================================================================================================================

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


#===========================================================================================================================
# Реєстр усіх типів графіків для ноутбука, CLI і експорту PNG: ключ -> клас-нащадок BaseChart
CHARTS: dict[str, type[BaseChart]] = {
    "headways": HeadwayHistogramChart,
    "busiest": BusiestStopsChart,
    "timespace": TimeSpaceChart,
    "heatmap": TravelTimeHeatmapChart,
}
