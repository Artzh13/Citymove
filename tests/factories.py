"""Спільні фабрики та фікстури для тестів (роль B / загальні утиліти)."""

from pathlib import Path

MINI_FEED_FILES: dict[str, str] = {
    "stops.txt": (
        "stop_id,stop_name,stop_lat,stop_lon\n"
        "A,Зупинка А,50.40,30.50\n"
        "B,Зупинка Б,50.41,30.51\n"
    ),
    "routes.txt": (
        "route_id,route_short_name,route_type\n"
        "r1,5,0\n"
    ),
    "trips.txt": (
        "route_id,service_id,trip_id\n"
        "r1,weekday,t1\n"
        "r_unknown,weekday,t2\n"
    ),
    "stop_times.txt": (
        "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "t1,08:10:00,08:10:00,B,2\n"
        "t1,08:00:00,08:00:00,A,1\n"
        "t2,09:00:00,09:00:00,A,1\n"
    ),
}


def write_feed(folder: str | Path, files: dict[str, str] | None = None) -> Path:
    """Записує словник GTFS-таблиць {ім'я_файлу: вміст} у папку та повертає її Path."""
    target = Path(folder)
    target.mkdir(parents=True, exist_ok=True)
    for name, content in (MINI_FEED_FILES if files is None else files).items():
        (target / name).write_text(content, encoding="utf-8")
    return target
