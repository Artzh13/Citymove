"""Текстові звіти про зупинки, рейси та маршрути."""
from ..domain import Network, Route, Schedule, Stop, StopNotFoundError, Trip, minutes_to_hhmm
from .stats import calculate_route_intervals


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


def print_stop_info(stop: Stop, routes: list[str] = None) -> None:
    """Одразу виводить текстову картку зупинки в консоль"""
    print(stop_info_table(stop, routes))


def _legacy_departure_rows(stop_query: str, trips: list[Trip]) -> list[tuple[int, Trip, str]]:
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
        idx = next((i for i, st in enumerate(trip.stop_times) if matches_stop(st[0])), None)
        if idx is not None:
            if idx == len(trip.stop_times) - 1:
                continue  # кінцева цього рейсу: звідси він уже не відправляється
            dep_min = trip.stop_times[idx][2]
            dest = trip.stop_times[-1][0] if trip.stop_times else (trip.route.stops[-1] if trip.route.stops else "Невідомо")
            matching_trips.append((dep_min, trip, dest))
        elif any(matches_stop(s) for s in trip.route.stops):
            dest = trip.route.stops[-1] if trip.route.stops else "Невідомо"
            matching_trips.append((trip.start_time, trip, dest))

    # Сортуємо за часом відправлення саме з цієї зупинки
    matching_trips.sort(key=lambda item: item[0])
    return matching_trips


def departure_board_table(stop_query: str, trips: Schedule | list[Trip], *,
                          start: float = 0, end: float = 1440, weekday: int = 0) -> str:
    """Повертає табло відправлень за stop_id та інтервалом часу.

    Сумісний виклик зі списком рейсів показує всі їхні відправлення.
    """
    width = 78
    border = "=" * width
    header = f" ТАБЛО ВІДПРАВЛЕНЬ: {stop_query.upper()} "
    if isinstance(trips, Schedule):
        matching_trips = [
            (departure, trip, trip.stop_times[-1].stop_id)
            for departure, trip in trips.departures(stop_query, start, end, weekday)
        ]
    else:
        matching_trips = _legacy_departure_rows(stop_query, trips)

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
            time_str = minutes_to_hhmm(dep_min) + ":00"

            route_str = trip.route.short_name
            type_str = trip.route.transport.name()

            if len(dest_str) > 30:
                dest_str = dest_str[:27] + "..."

            lines.append(
                f"| {time_str:^10} | {route_str:^10} | {type_str:^12} | {dest_str:<32} |"
            )

    lines.append(border)
    return "\n".join(lines)


def print_departures_board(stop_name: str, trips: Schedule | list[Trip], *,
                           start: float = 0, end: float = 1440, weekday: int = 0) -> None:
    """Одразу виводить текстове табло відправлень для конкретної зупинки в консоль"""
    print(departure_board_table(stop_name, trips, start=start, end=end, weekday=weekday))


print_depatrures_board = print_departures_board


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


def print_route_intervals(route_id: str, trips: list[Trip]) -> None:
    """Одразу виводить текстову таблицю інтервалів у консоль."""
    print(route_intervals_table(route_id, trips))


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
        first_dep = minutes_to_hhmm(route_trips[0].start_time)
        last_dep = minutes_to_hhmm(route_trips[-1].start_time)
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
