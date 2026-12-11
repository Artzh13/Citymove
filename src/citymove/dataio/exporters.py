"""Експорт транспортної мережі в JSON і таблиці GTFS."""

import csv
import json
from abc import ABC, abstractmethod
from collections.abc import Iterable, Sequence
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from threading import Lock

from ..domain import Network, network_to_dict
from .readers import WEEKDAY_COLUMNS

_CSV_PUBLISH_LOCK = Lock()


class Exporter(ABC):
    """Спільний інтерфейс експорту мережі у вибраний формат."""

    @abstractmethod
    def export(self, network: Network, path: str | Path) -> None:
        """Зберігає мережу за вказаним шляхом."""


class JsonExporter(Exporter):
    """Записує мережу за спільним JSON-контрактом предметної моделі."""

    def export(self, network: Network, path: str | Path) -> None:
        """Записує файл JSON у UTF-8 зі збереженням українських назв."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        contents = json.dumps(network_to_dict(network), ensure_ascii=False)
        with TemporaryDirectory(dir=target.parent) as temporary:
            staged = Path(temporary) / target.name
            staged.write_text(contents, encoding="utf-8")
            staged.replace(target)


class CsvExporter(Exporter):
    """Записує папку з CSV-таблицями, яку читає load_network."""

    def export(self, network: Network, path: str | Path) -> None:
        """Експортує зупинки, маршрути, рейси, час, календар і часову зону."""
        folder = Path(path)
        folder.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=folder.parent) as temporary:
            staged = Path(temporary) / "feed"
            staged.mkdir()
            self._write_feed(network, staged)
            with _CSV_PUBLISH_LOCK:
                if folder.is_dir():
                    self._replace_tables(staged, folder)
                else:
                    staged.rename(folder)

    @staticmethod
    def _replace_tables(staged: Path, folder: Path) -> None:
        tables = list(staged.iterdir())
        previous = staged.parent / "previous"
        previous.mkdir()
        for table in tables:
            target = folder / table.name
            if target.is_dir():
                raise IsADirectoryError(target)
            if target.exists() or target.is_symlink():
                copy2(target, previous / table.name, follow_symlinks=False)

        replaced = []
        try:
            for table in tables:
                target = folder / table.name
                table.replace(target)
                replaced.append(target)
        except OSError:
            for target in reversed(replaced):
                backup = previous / target.name
                if backup.exists() or backup.is_symlink():
                    backup.replace(target)
                else:
                    target.unlink()
            raise

    @staticmethod
    def _write_feed(network: Network, folder: Path) -> None:
        _write_table(folder / "stops.txt", ("stop_id", "stop_name", "stop_lat", "stop_lon"),
                     ((s.stop_id, s.name, s.lat, s.lon) for s in network.stops.values()))
        _write_table(folder / "routes.txt", ("route_id", "route_short_name", "route_type"),
                     ((r.route_id, r.short_name, r.transport.gtfs_type)
                      for r in network.routes.values()))
        _write_table(folder / "trips.txt", ("route_id", "service_id", "trip_id", "direction_id"),
                     ((t.route.route_id, t.service_id, t.trip_id, t.direction_id)
                      for t in network.trips.values()))
        _write_table(folder / "stop_times.txt",
                     ("trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"),
                     ((trip.trip_id, _gtfs_time(arr), _gtfs_time(dep), sid, seq)
                      for trip in network.trips.values()
                      for seq, (sid, arr, dep) in enumerate(trip.stop_times, 1)))

        services = network.calendar.days.keys() | {t.service_id for t in network.trips.values()}
        _write_table(folder / "calendar.txt", ("service_id", *WEEKDAY_COLUMNS,
                                               "start_date", "end_date"),
                     ((service,
                       *(int(network.calendar.is_active(service, day)) for day in range(7)),
                       "20000101", "20991231") for service in sorted(services)))
        _write_table(folder / "agency.txt", ("agency_name", "agency_url", "agency_timezone"),
                     (("CityMove", "https://github.com/Artzh13/Citymove",
                       getattr(network, "timezone", "UTC")),))


def _write_table(path: Path, header: Sequence[str], rows: Iterable[Sequence[object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def _gtfs_time(minutes: int) -> str:
    hours, minute = divmod(minutes, 60)
    return f"{hours:02d}:{minute:02d}:00"


EXPORTERS: dict[str, Exporter] = {"json": JsonExporter(), "csv": CsvExporter()}


def export_network(network: Network, fmt: str, path: str | Path) -> None:
    """Зберігає мережу у форматі json або csv, інакше підіймає ValueError."""
    if fmt not in EXPORTERS:
        raise ValueError(f"Невідомий формат експорту: {fmt}")
    EXPORTERS[fmt].export(network, path)
