"""Базові показники рейсів і зупинок."""
from ..domain import Network, Trip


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


def calculate_route_intervals(trips: list[Trip], route_id: str) -> list[int]:
    """Допоміжна функція для розрахунку інтервалів (у хвилинах) між рейсами одного маршруту."""
    route_trips = [t for t in trips if t.route.route_id == route_id]
    route_trips.sort(key=lambda t: t.start_time)

    intervals = []
    for i in range(1, len(route_trips)):
        intervals.append(route_trips[i].start_time - route_trips[i-1].start_time)
    return intervals
