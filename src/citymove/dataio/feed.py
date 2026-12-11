"""Адаптер та контекстний менеджер GtfsFeed для читання GTFS із папки або zip (роль B)."""

import csv
import io
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from ..domain import ScheduleError
from .readers import StopTimeRow, parse_stop_times


class GtfsFeed:
    """
    Єдиний інтерфейс читання GTFS-фіда з папки або з .zip без розпакування (Adapter).
    Zip відкривається в __enter__ і закривається в __exit__ (Context Manager):

        with GtfsFeed('data/gtfs_kyiv.zip') as feed:
            for row in feed.rows('stops.txt'): ...

    Папку можна читати й без with.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._zip: zipfile.ZipFile | None = None
        self._members: dict[str, str] = {}

    def __enter__(self) -> "GtfsFeed":
        if not self.path.exists():
            raise ScheduleError(f"Фід не знайдено: {self.path}")
        if self.is_zip:
            try:
                self._zip = zipfile.ZipFile(self.path)
            except zipfile.BadZipFile:
                raise ScheduleError(f"Пошкоджений zip-архів фіда: {self.path}") from None
            # деякі фіди пакують файли в підпапку архіву, тому шукаємо за кінцем імені
            for member in self._zip.namelist():
                if not member.endswith("/") and not member.startswith("__MACOSX"):
                    self._members.setdefault(member.rsplit("/", 1)[-1], member)
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if self._zip:
            self._zip.close()
            self._zip = None
            self._members = {}
        # False — виняток з тіла with не «ковтаємо»
        return False

    @property
    def is_zip(self) -> bool:
        """True, якщо фід — zip-архів."""
        return self.path.suffix.lower() == ".zip"

    def _require_open(self) -> None:
        # у неіснуючому фіді просто немає файлів, а наявний zip читається лише всередині with
        if self.is_zip and self._zip is None and self.path.exists():
            raise ScheduleError(f"Zip-фід {self.path.name} треба відкрити через 'with GtfsFeed(...)'")

    def has(self, name: str) -> bool:
        """Перевіряє, чи є у фіді файл name (напр. 'calendar.txt')."""
        self._require_open()
        if self._zip:
            return name in self._members
        return (self.path / name).is_file()

    def open(self, name: str) -> io.TextIOBase:
        """Відкриває файл фіда як текстовий потік (BOM у UTF-8 відкидається)."""
        self._require_open()
        if self._zip:
            if name not in self._members:
                raise ScheduleError(f"Файл {name} відсутній в архіві {self.path.name}")
            return io.TextIOWrapper(self._zip.open(self._members[name]), encoding="utf-8-sig", newline="")
        return open(self.path / name, encoding="utf-8-sig", newline="")

    def header(self, name: str) -> list[str]:
        """Повертає назви колонок файлу (порожній список для порожнього файлу)."""
        with self.open(name) as file:
            return csv.DictReader(file).fieldnames or []

    def rows(self, name: str) -> Iterator[dict[str, str]]:
        """Построчно віддає рядки файлу у вигляді словників {колонка: значення}."""
        with self.open(name) as file:
            yield from csv.DictReader(file)

    def iter_stop_times(self) -> Iterator[StopTimeRow]:
        """Потоково читає stop_times.txt фіда, як і iter_stop_times(path)."""
        return parse_stop_times(self.rows("stop_times.txt"), f"{self.path.name}/stop_times.txt")

    def __repr__(self) -> str:
        return f"GtfsFeed({str(self.path)!r})"


@contextmanager
def open_feed(source: str | Path | GtfsFeed) -> Iterator[GtfsFeed]:
    """
    Дає відкритий GtfsFeed для шляху до папки, шляху до zip або вже відкритого фіда.
    Чужий GtfsFeed не закриваємо — ним керує той, хто його відкрив.
    """
    if isinstance(source, GtfsFeed):
        yield source
    else:
        with GtfsFeed(source) as feed:
            yield feed
