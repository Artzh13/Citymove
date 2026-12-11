"""Адаптер транспортної мережі до pandas."""
import pandas as pd

from ..domain import Network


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
