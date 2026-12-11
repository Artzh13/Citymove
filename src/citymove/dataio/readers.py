"""Базові потокові читачі CSV, парсер часу, часові зони та рядки stop_times (роль B)."""

import csv
from pathlib import Path
from typing import Iterable, Iterator, NamedTuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..domain import ScheduleError

WEEKDAY_COLUMNS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class StopTimeRow(NamedTuple):
    """Типізований рядок файлу stop_times.txt для потокового читання."""

    trip_id: str
    stop_sequence: int
    stop_id: str
    arrival: int
    departure: int


StopTimeRecord = StopTimeRow


def read_csv(path: str | Path) -> Iterator[dict[str, str]]:
    """
    Построчно читає GTFS csv-файл.

    :param path: шлях до файлу
    :return: генератор рядків у вигляді словників {назва_колонки: значення}
    """
    with open(path, mode="r", encoding="utf-8-sig", newline="") as file:
        yield from csv.DictReader(file)


def time_to_minutes(time_str: str) -> int:
    """
    Перетворює GTFS-час «HH:MM:SS» на хвилини від опівночі.
    Години можуть бути більшими за 24 (рейси після опівночі, напр. «25:10:00» -> 1510).

    :param time_str: час у форматі «HH:MM:SS»
    :return: кількість хвилин від опівночі (секунди відкидаються)
    :raises ScheduleError: якщо формат часу некоректний
    """
    try:
        hours, minutes, _seconds = map(int, time_str.strip().split(":"))
    except ValueError:
        raise ScheduleError(f"Некоректний час у розкладі: '{time_str}'") from None
    return hours * 60 + minutes


def parse_stop_time(row: dict[str, str], path: str | Path = "<stream>", line_num: int = 2) -> StopTimeRow:
    """
    Перетворює один рядок stop_times.txt на типізований StopTimeRow.

    :param row: словник {назва_колонки: значення}
    :param path: назва джерела для повідомлень про помилки
    :param line_num: номер рядка у файлі для діагностики
    :return: іменований кортеж StopTimeRow
    :raises ScheduleError: якщо відсутні обов'язкові колонки або дані рядка некоректні
    """
    try:
        trip_id = row["trip_id"].strip()
        stop_id = row["stop_id"].strip()
        seq_str = row["stop_sequence"].strip()
        arr_str = row["arrival_time"]
        dep_str = row["departure_time"]
    except KeyError as exc:
        raise ScheduleError(f"У файлі {path} відсутня обов'язкова колонка: {exc}") from None

    if not trip_id or not stop_id:
        raise ScheduleError(f"Рядок {line_num} у {path}: порожній trip_id або stop_id")

    try:
        stop_sequence = int(seq_str)
    except ValueError:
        raise ScheduleError(f"Рядок {line_num} у {path}: некоректний stop_sequence '{seq_str}'") from None

    if stop_sequence < 0:
        raise ScheduleError(f"Рядок {line_num} у {path}: від'ємний stop_sequence ({stop_sequence})")

    return StopTimeRow(
        trip_id=trip_id,
        stop_sequence=stop_sequence,
        stop_id=stop_id,
        arrival=time_to_minutes(arr_str),
        departure=time_to_minutes(dep_str),
    )


def parse_stop_times(rows: Iterable[dict[str, str]], path: str | Path) -> Iterator[StopTimeRow]:
    """
    Перетворює рядки stop_times.txt на потік StopTimeRow (спільно для файлу і GtfsFeed).

    :param rows: рядки stop_times.txt у вигляді словників
    :param path: назва джерела для повідомлень про помилки
    :return: генератор StopTimeRow(trip_id, stop_sequence, stop_id, arrival, departure)
    :raises ScheduleError: якщо відсутні обов'язкові колонки або дані рядка некоректні
    """
    for line_num, row in enumerate(rows, start=2):
        yield parse_stop_time(row, path=path, line_num=line_num)


def iter_stop_times(path: str | Path) -> Iterator[StopTimeRow]:
    """
    Потоково читає stop_times.txt без завантаження всього файлу в пам'ять (Iterator).

    :param path: шлях до файлу stop_times.txt
    :return: генератор StopTimeRow(trip_id, stop_sequence, stop_id, arrival, departure)
    :raises FileNotFoundError: якщо файл за вказаним шляхом не існує
    :raises ScheduleError: якщо відсутні обов'язкові колонки або дані рядка некоректні
    """
    yield from parse_stop_times(read_csv(path), path)


def load_agency_timezone(path: str | Path) -> str:
    """
    Зчитує та валідує часову зону агентства з agency.txt.

    :param path: шлях до agency.txt
    :return: назва часової зони (наприклад, 'Europe/Kyiv')
    :raises ScheduleError: якщо файл не знайдено, поле agency_timezone відсутнє або зона некоректна
    """
    path = Path(path)
    if not path.exists():
        raise ScheduleError(f"Файл agency не знайдено: {path}")
    return parse_agency_timezone(read_csv(path))


def parse_agency_timezone(rows: Iterable[dict[str, str]]) -> str:
    """
    Бере та валідує часову зону з першого запису agency.txt.

    :param rows: рядки agency.txt (з read_csv або GtfsFeed.rows)
    :return: назва часової зони
    :raises ScheduleError: якщо поле agency_timezone відсутнє, зона некоректна або записів немає
    """
    for row in rows:
        tz_name = row.get("agency_timezone", "").strip()
        if not tz_name:
            raise ScheduleError("Поле 'agency_timezone' порожнє або відсутнє в agency.txt")
        try:
            ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, KeyError, ValueError):
            raise ScheduleError(f"Некоректна або невідома часова зона: '{tz_name}'") from None
        return tz_name

    raise ScheduleError("Файл agency.txt не містить жодного запису")


def get_timezone(tz_name: str) -> ZoneInfo:
    """
    Повертає об'єкт ZoneInfo для заданої назви часової зони.

    :param tz_name: назва часової зони за стандартом IANA (напр. 'Europe/Kyiv')
    :return: об'єкт ZoneInfo
    :raises ScheduleError: якщо назву зони не знайдено в базі даних IANA
    """
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        raise ScheduleError(f"Невідома або некоректна часова зона: '{tz_name}'") from None
