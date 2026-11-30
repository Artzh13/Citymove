import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
from .domain import Stop, Trip, Route, StopNotFoundError, Bus, Network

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
    """Графік 1: гістограма розподілу інтервалів руху"""
    if not headways:
        raise ValueError("Немає інтервалів для побудови гістограми")
    fig, ax = new_axes("Розподіл інтервалів руху", "Інтервал між рейсами, хв", "Кількість інтервалів")
    ax.hist(headways, bins=range(0, max(headways) + bin_size, bin_size), color=PRIMARY_COLOR,
            edgecolor=BACKGROUND, linewidth=2)
    return fig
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
    """Графік 2: стовпчикова діаграма Top-N найзавантаженіших зупинок (найбільша — зверху)"""
    if not stops:
        raise ValueError("Немає зупинок для побудови діаграми")
    fig, ax = new_axes(f"Top-{len(stops)} найзавантаженіших зупинок", "Кількість з'єднань")
    bars = ax.barh([name for name, _ in stops][::-1], [count for _, count in stops][::-1], color=PRIMARY_COLOR)
    ax.bar_label(bars, padding=4)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()  # щоб довгі назви зупинок не обрізались
    return fig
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
        if calendar_obj is not None and hasattr(calendar_obj, "days"):
            for s_id, days in calendar_obj.days.items():
                for d in days:
                    cal_rows.append({"service_id": s_id, "weekday": int(d)})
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
