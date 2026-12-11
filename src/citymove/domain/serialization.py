"""Серіалізація та відновлення транспортної мережі у форматі JSON-словника (контракт v1)."""

from typing import Any

from .network import Network
from .entities import Route, Stop, Trip
from .errors import ScheduleError
from .schedule import ServiceCalendar
from .transport import TransportFactory

FORMAT_NAME = "citymove-network"
FORMAT_VERSION = 1


def network_to_dict(net: Network) -> dict[str, Any]:
    """
    Перетворює транспортну мережу у JSON-сумісний словник.

    Зберігаються лише первинні дані (зупинки, маршрути, рейси, календар).
    Похідний список суміжності `edges` не серіалізується, бо автоматично
    відбудовується через `Network.add_trip()` під час відновлення.
    """
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "transfer_time": net.transfer_time,
        "timezone": getattr(net, "timezone", "UTC"),
        "calendar": {sid: sorted(days) for sid, days in net.calendar.days.items()},
        "stops": [
            {"id": s.stop_id, "name": s.name, "lat": s.lat, "lon": s.lon}
            for s in net.stops.values()
        ],
        "routes": [
            {
                "id": r.route_id,
                "short_name": r.short_name,
                "transport": getattr(r.transport, "kind", "bus"),
                "stops": list(r.stops),
            }
            for r in net.routes.values()
        ],
        "trips": [
            {
                "id": t.trip_id,
                "route": t.route.route_id,
                "service": t.service_id,
                "direction_id": t.direction_id,
                "stop_times": [list(st) for st in t.stop_times],
            }
            for t in net.trips.values()
        ],
    }


def network_from_dict(data: dict[str, Any]) -> Network:
    """
    Відновлює об'єкт Network зі словника формату `citymove-network` v1.

    Винятки:
        ScheduleError: Якщо формат або версія не підтримуються чи дані пошкоджені.
    """
    if not isinstance(data, dict) or data.get("format") != FORMAT_NAME or data.get("version") != FORMAT_VERSION:
        raise ScheduleError(
            f"Непідтримуваний формат мережі: {data.get('format') if isinstance(data, dict) else type(data).__name__} "
            f"v{data.get('version') if isinstance(data, dict) else '?'}"
        )

    net = Network(transfer_time=data.get("transfer_time", 5))
    net.timezone = data.get("timezone", "UTC")
    net.calendar = ServiceCalendar({sid: set(days) for sid, days in data.get("calendar", {}).items()})

    for s in data.get("stops", []):
        net.add_node(Stop(s["id"], s["name"], float(s["lat"]), float(s["lon"])))

    for r in data.get("routes", []):
        transport = TransportFactory.get(r["transport"])
        net.add_route(Route(r["id"], r["short_name"], transport, r["stops"]))

    for t in data.get("trips", []):
        times = [(str(st[0]), int(st[1]), int(st[2])) for st in t["stop_times"]]
        start_time = times[0][2] if times else 0
        route = net.routes.get(t["route"])
        if route is None:
            raise ScheduleError(f"Маршрут '{t['route']}' для рейсу '{t['id']}' не знайдено.")
        net.add_trip(Trip(t["id"], route, start_time, t["service"], times, t.get("direction_id", 0)))

    return net
