import os
import inspect
import json
import math
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from src.citymove.dataio import (
    DEFAULT_CACHE_FILENAME, fix_midnight, get_timezone, is_cache_valid,
    load_agency_timezone, load_network, time_to_minutes, validate_feed,
    iter_stop_times, load_stop_times, GtfsFeed, load_calendar,
    EXPORTERS, CsvExporter, JsonExporter, RadialRingBuilder, export_network,
)
from src.citymove.core import network_diameter
from src.citymove.domain import (
    RouteNotFoundError, ScheduleError, StopNotFoundError, Tram, Trip,
    network_from_dict, network_to_dict,
)

FEED = {
    'stops.txt': "stop_id,stop_name,stop_lat,stop_lon\n"
                 "A,Зупинка А,50.40,30.50\n"
                 "B,Зупинка Б,50.41,30.51\n",
    'routes.txt': "route_id,route_short_name,route_type\n"
                  "r1,5,0\n",
    'trips.txt': "route_id,service_id,trip_id\n"
                 "r1,weekday,t1\n"
                 "r_unknown,weekday,t2\n",
    'stop_times.txt': "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                      "t1,08:10:00,08:10:00,B,2\n"
                      "t1,08:00:00,08:00:00,A,1\n"
                      "t2,09:00:00,09:00:00,A,1\n",
}


class TestDataio(unittest.TestCase):

    def test_time_to_minutes(self):
        """Звичайний час і час після опівночі (межовий випадок GTFS)."""
        self.assertEqual(time_to_minutes("08:30:00"), 510)
        self.assertEqual(time_to_minutes("25:10:00"), 1510)

    def test_time_to_minutes_invalid(self):
        """Некоректний формат часу має кидати ScheduleError."""
        for bad in ("8:30", "aa:bb:cc", ""):
            with self.assertRaises(ScheduleError):
                time_to_minutes(bad)

    def test_fix_midnight(self):
        """Час, що «стрибає назад» після опівночі, отримує +1440 хв."""
        schedule = [("A", 1430, 1430), ("B", 5, 5)]
        self.assertEqual(fix_midnight(schedule), [("A", 1430, 1430), ("B", 1445, 1445)])

    def test_load_network(self):
        """Повне завантаження: сутності зіставлені за ключами, рейс без маршруту пропущено."""
        with tempfile.TemporaryDirectory() as folder:
            for name, content in FEED.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as file:
                    file.write(content)
            network = load_network(folder)

        route = network.routes['r1']
        self.assertEqual(route.stops, ["A", "B"])
        self.assertIsInstance(route.transport, Tram)

        trip = network.trips['t1']
        self.assertIs(trip.route, route)
        self.assertEqual(trip.start_time, 480)
        self.assertNotIn('t2', network.trips)

        self.assertEqual(network.edges['A'], [("B", 480, 10, "t1")])
        self.assertEqual(network.timezone, "UTC")

    def test_load_agency_timezone_valid(self):
        """Коректне завантаження та парсинг часової зони з agency.txt."""
        with tempfile.TemporaryDirectory() as folder:
            agency_file = os.path.join(folder, 'agency.txt')
            with open(agency_file, 'w', encoding='utf-8') as f:
                f.write("agency_name,agency_url,agency_timezone\n"
                        "KyivPastrans,https://kpt.kyiv.ua,Europe/Kyiv\n")

            tz = load_agency_timezone(agency_file)
            self.assertEqual(tz, "Europe/Kyiv")
            tz_obj = get_timezone(tz)
            self.assertEqual(tz_obj.key, "Europe/Kyiv")

    def test_load_agency_timezone_invalid(self):
        """Помилкові та межові дані: невідома часова зона або відсутнє поле."""
        with tempfile.TemporaryDirectory() as folder:
            agency_file = os.path.join(folder, 'agency.txt')
            # Невідома часова зона
            with open(agency_file, 'w', encoding='utf-8') as f:
                f.write("agency_name,agency_url,agency_timezone\n"
                        "KyivPastrans,https://kpt.kyiv.ua,Unknown/Timezone_123\n")

            with self.assertRaises(ScheduleError):
                load_agency_timezone(agency_file)

            # Порожнє поле
            with open(agency_file, 'w', encoding='utf-8') as f:
                f.write("agency_name,agency_url,agency_timezone\n"
                        "KyivPastrans,https://kpt.kyiv.ua,\n")

            with self.assertRaises(ScheduleError):
                load_agency_timezone(agency_file)

    def test_validate_feed_valid_with_agency(self):
        """Валідація коректного фіда: повертає FeedValidationReport без помилок."""
        feed = dict(FEED)
        feed['agency.txt'] = ("agency_name,agency_url,agency_timezone\n"
                              "KyivPastrans,https://kpt.kyiv.ua,Europe/Kyiv\n")
        with tempfile.TemporaryDirectory() as folder:
            for name, content in feed.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            report = validate_feed(folder)
            
            self.assertFalse(report.is_valid)
            self.assertTrue(any("r_unknown" in err for err in report.errors))
            
            clean_feed = dict(FEED)
            clean_feed['trips.txt'] = "route_id,service_id,trip_id\nr1,weekday,t1\n"
            clean_feed['stop_times.txt'] = (
                "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                "t1,08:00:00,08:00:00,A,1\n"
                "t1,08:10:00,08:10:00,B,2\n"
            )
            clean_feed['agency.txt'] = feed['agency.txt']

            with tempfile.TemporaryDirectory() as clean_folder:
                for name, content in clean_feed.items():
                    with open(os.path.join(clean_folder, name), 'w', encoding='utf-8') as f:
                        f.write(content)
                clean_report = validate_feed(clean_folder)
                self.assertTrue(clean_report.is_valid)
                self.assertEqual(len(clean_report.errors), 0)

    def test_validate_feed_missing_column_and_integrity(self):
        """Тест на помилкові дані: відсутня обов'язкова колонка та порушення цілісності."""
        bad_feed = {
            'stops.txt': "stop_id,stop_name\nA,Зупинка А\n", 
            'routes.txt': "route_id,route_short_name,route_type\nr1,5,0\n",
            'trips.txt': "route_id,service_id,trip_id\nr1,weekday,t1\n",
            'stop_times.txt': "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                              "t1,08:00:00,08:00:00,GHOST_STOP,1\n",
        }
        with tempfile.TemporaryDirectory() as folder:
            for name, content in bad_feed.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            report = validate_feed(folder)
            self.assertFalse(report.is_valid)
            self.assertTrue(any("stop_lat" in err for err in report.errors))

            with self.assertRaises(ScheduleError):
                validate_feed(folder, strict=True)

    def test_load_network_with_agency_timezone(self):
        """load_network зчитує agency.txt і встановлює timezone для Network."""
        feed = dict(FEED)
        feed['agency.txt'] = ("agency_name,agency_url,agency_timezone\n"
                              "KPT,https://kpt.ua,Europe/Kyiv\n")
        with tempfile.TemporaryDirectory() as folder:
            for name, content in feed.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            network = load_network(folder)
            self.assertEqual(network.timezone, "Europe/Kyiv")
            
    def test_validate_feed_missing_files(self):
        """Перевірка реакції валідатора на повністю порожню папку або відсутність файлів."""
        with tempfile.TemporaryDirectory() as folder:
            report = validate_feed(folder)
            self.assertFalse(report.is_valid)
            #перевіряємо, що у звіті є помилки про відсутність обов'язкових файлів
            self.assertTrue(any("відсутній" in err for err in report.errors))
            
            #в strict-режимі має кидати помилку ScheduleError
            with self.assertRaises(ScheduleError):
                validate_feed(folder, strict=True)


    def test_load_network_creates_cache(self):
        """1. Перевірка створення файлу бінарного кешу при use_cache=True."""
        with tempfile.TemporaryDirectory() as folder:
            for name, content in FEED.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            cache_file = os.path.join(folder, DEFAULT_CACHE_FILENAME)
            self.assertFalse(os.path.exists(cache_file))

            net = load_network(folder, use_cache=True)
            self.assertTrue(os.path.exists(cache_file))
            self.assertEqual(len(net.stops), 2)
            self.assertEqual(len(net.trips), 1)

    def test_load_network_reads_from_cache(self):
        """2. Перевірка коректного завантаження даних із кешу без вихідних CSV."""
        with tempfile.TemporaryDirectory() as folder:
            for name, content in FEED.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            net_original = load_network(folder, use_cache=True)

            # Видаляємо вихідні CSV-файли з папки
            for name in FEED:
                os.remove(os.path.join(folder, name))

            # Завантажуємо знову — мережа має успішно відновитися з бінарного кешу
            net_cached = load_network(folder, use_cache=True)

            self.assertEqual(set(net_cached.stops.keys()), set(net_original.stops.keys()))
            self.assertEqual(set(net_cached.routes.keys()), set(net_original.routes.keys()))
            self.assertEqual(set(net_cached.trips.keys()), set(net_original.trips.keys()))
            self.assertEqual(net_cached.edges, net_original.edges)
            self.assertEqual(net_cached.timezone, net_original.timezone)

    def test_cache_invalidation_when_source_files_updated(self):
        """3. Інвалідація кешу: при оновленні текстових файлів кеш автоматично оновлюється."""
        with tempfile.TemporaryDirectory() as folder:
            for name, content in FEED.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            net1 = load_network(folder, use_cache=True)
            self.assertEqual(len(net1.stops), 2)

            cache_file = os.path.join(folder, DEFAULT_CACHE_FILENAME)
            cache_mtime = os.path.getmtime(cache_file)

            # Оновлюємо stops.txt (додаємо зупинку C) і встановлюємо новіший mtime
            stops_file = os.path.join(folder, 'stops.txt')
            with open(stops_file, 'a', encoding='utf-8') as f:
                f.write("C,Зупинка В,50.42,30.52\n")

            new_time = cache_mtime + 5
            os.utime(stops_file, (new_time, new_time))

            self.assertFalse(is_cache_valid(folder, cache_file))

            # Перезавантажуємо — має спрацювати інвалідація та додатися зупинка C
            net2 = load_network(folder, use_cache=True)
            self.assertEqual(len(net2.stops), 3)
            self.assertIn("C", net2.stops)

    def test_corrupted_cache_fallback(self):
        """4. Стійкість: якщо файл кешу пошкоджено, відбувається відновлення з вихідних CSV."""
        with tempfile.TemporaryDirectory() as folder:
            for name, content in FEED.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            cache_file = os.path.join(folder, DEFAULT_CACHE_FILENAME)
            # Записуємо сміття у файл кешу
            with open(cache_file, 'wb') as f:
                f.write(b"CORRUPTED_CACHE_CONTENT_NOT_A_VALID_PICKLE")

            # Встановлюємо mtime для кешу новішим, ніж у текстових файлів
            now = os.path.getmtime(os.path.join(folder, 'stops.txt')) + 10
            os.utime(cache_file, (now, now))

            # Функція має безпечно проігнорувати битий кеш і завантажити з CSV
            net = load_network(folder, use_cache=True)
            self.assertEqual(len(net.stops), 2)
            self.assertIn("A", net.stops)

    def test_load_network_creates_cache(self):
        """1. Перевірка створення файлу бінарного кешу при use_cache=True."""
        with tempfile.TemporaryDirectory() as folder:
            for name, content in FEED.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            cache_file = os.path.join(folder, DEFAULT_CACHE_FILENAME)
            self.assertFalse(os.path.exists(cache_file))

            net = load_network(folder, use_cache=True)
            self.assertTrue(os.path.exists(cache_file))
            self.assertEqual(len(net.stops), 2)
            self.assertEqual(len(net.trips), 1)

    def test_load_network_reads_from_cache(self):
        """2. Перевірка коректного завантаження даних із кешу без вихідних CSV."""
        with tempfile.TemporaryDirectory() as folder:
            for name, content in FEED.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            net_original = load_network(folder, use_cache=True)

            # Видаляємо вихідні CSV-файли з папки
            for name in FEED:
                os.remove(os.path.join(folder, name))

            # Завантажуємо знову — мережа має успішно відновитися з бінарного кешу
            net_cached = load_network(folder, use_cache=True)

            self.assertEqual(set(net_cached.stops.keys()), set(net_original.stops.keys()))
            self.assertEqual(set(net_cached.routes.keys()), set(net_original.routes.keys()))
            self.assertEqual(set(net_cached.trips.keys()), set(net_original.trips.keys()))
            self.assertEqual(net_cached.edges, net_original.edges)
            self.assertEqual(net_cached.timezone, net_original.timezone)

    def test_cache_invalidation_when_source_files_updated(self):
        """3. Інвалідація кешу: при оновленні текстових файлів кеш автоматично оновлюється."""
        with tempfile.TemporaryDirectory() as folder:
            for name, content in FEED.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            net1 = load_network(folder, use_cache=True)
            self.assertEqual(len(net1.stops), 2)

            cache_file = os.path.join(folder, DEFAULT_CACHE_FILENAME)
            cache_mtime = os.path.getmtime(cache_file)

            # Оновлюємо stops.txt (додаємо зупинку C) і встановлюємо новіший mtime
            stops_file = os.path.join(folder, 'stops.txt')
            with open(stops_file, 'a', encoding='utf-8') as f:
                f.write("C,Зупинка В,50.42,30.52\n")

            new_time = cache_mtime + 5
            os.utime(stops_file, (new_time, new_time))

            self.assertFalse(is_cache_valid(folder, cache_file))

            # Перезавантажуємо — має спрацювати інвалідація та додатися зупинка C
            net2 = load_network(folder, use_cache=True)
            self.assertEqual(len(net2.stops), 3)
            self.assertIn("C", net2.stops)

    def test_corrupted_cache_fallback(self):
        """4. Стійкість: якщо файл кешу пошкоджено, відбувається відновлення з вихідних CSV."""
        with tempfile.TemporaryDirectory() as folder:
            for name, content in FEED.items():
                with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                    f.write(content)

            cache_file = os.path.join(folder, DEFAULT_CACHE_FILENAME)
            # Записуємо сміття у файл кешу
            with open(cache_file, 'wb') as f:
                f.write(b"CORRUPTED_CACHE_CONTENT_NOT_A_VALID_PICKLE")

            # Встановлюємо mtime для кешу новішим, ніж у текстових файлів
            now = os.path.getmtime(os.path.join(folder, 'stops.txt')) + 10
            os.utime(cache_file, (now, now))

            # Функція має безпечно проігнорувати битий кеш і завантажити з CSV
            net = load_network(folder, use_cache=True)
            self.assertEqual(len(net.stops), 2)
            self.assertIn("A", net.stops)

    """Тести для потокового генератора iter_stop_times."""

    def _write_csv(self, directory: str, content: str) -> Path:
        file_path = Path(directory) / 'stop_times.txt'
        file_path.write_text(content, encoding='utf-8')
        return file_path

    def test_is_generator_and_streams_valid_rows(self) -> None:
        """Перевіряє, що функція є генератором і коректно парсить валідні рядки."""
        self.assertTrue(inspect.isgeneratorfunction(iter_stop_times))
        csv_data = (
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
            "T1,08:00:00,08:02:00,S1,1\n"
            "T1,25:10:00,25:12:00,S2,2\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_csv(tmp, csv_data)
            gen = iter_stop_times(path)
            first = next(gen)
            self.assertEqual(first, ('T1', 1, 'S1', 480, 482))
            second = next(gen)
            self.assertEqual(second, ('T1', 2, 'S2', 1510, 1512))
            with self.assertRaises(StopIteration):
                next(gen)

    def test_empty_file_with_header_only_yields_nothing(self) -> None:
        """Межовий випадок: файл лише із заголовком повертає порожній потік."""
        csv_data = "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_csv(tmp, csv_data)
            self.assertEqual(list(iter_stop_times(path)), [])

    def test_invalid_stop_sequence_raises_schedule_error(self) -> None:
        """Помилкові дані: нечисловий або від'ємний stop_sequence викликає ScheduleError."""
        csv_data = (
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
            "T1,08:00:00,08:02:00,S1,abc\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_csv(tmp, csv_data)
            with self.assertRaises(ScheduleError):
                list(iter_stop_times(path))

    def test_missing_required_column_raises_schedule_error(self) -> None:
        """Помилкові дані: відсутність обов'язкової колонки викликає ScheduleError."""
        csv_data = (
            "trip_id,arrival_time,departure_time,stop_id\n"
            "T1,08:00:00,08:02:00,S1\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_csv(tmp, csv_data)
            with self.assertRaises(ScheduleError):
                list(iter_stop_times(path))

    def test_load_stop_times_integration(self) -> None:
        """Перевіряє сумісність оновленої load_stop_times із iter_stop_times."""
        csv_data = (
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
            "T1,00:05:00,00:06:00,S2,2\n"
            "T1,23:50:00,23:55:00,S1,1\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_csv(tmp, csv_data)
            result = load_stop_times(path)
            self.assertEqual(result['T1'], [('S1', 1430, 1435), ('S2', 1445, 1446)])


MINI_FEED = Path(__file__).parent / 'fixtures' / 'mini_gtfs'
KYIV_FEED = Path(__file__).resolve().parents[1] / 'data' / 'gtfs_static'


def zip_feed(folder: Path, zip_path: Path, prefix: str = '') -> Path:
    """Пакує всі .txt фіда в zip (prefix — підпапка всередині архіву)."""
    with zipfile.ZipFile(zip_path, 'w') as archive:
        for file in Path(folder).glob('*.txt'):
            archive.write(file, prefix + file.name)
    return zip_path


class TestGtfsFeed(unittest.TestCase):
    """Тести GtfsFeed: читання фіда з папки і з zip без розпакування (тиждень 6)."""

    def test_zip_and_folder_give_same_network(self):
        """Zip і папка дають однакову мережу: кількості, ребра, часова зона."""
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = zip_feed(MINI_FEED, Path(tmp) / 'mini.zip')
            from_zip = load_network(zip_path)
        from_folder = load_network(MINI_FEED)

        self.assertEqual(len(from_zip.stops), len(from_folder.stops))
        self.assertEqual(len(from_zip.routes), len(from_folder.routes))
        self.assertEqual(len(from_zip.trips), len(from_folder.trips))
        self.assertEqual(from_zip.edges, from_folder.edges)
        self.assertEqual(from_zip.timezone, "Europe/Kyiv")

    def test_zip_with_subfolder_and_open_feed_reused(self):
        """Файли в підпапці архіву знаходяться; відкритий фід годиться і для валідації, і для мережі."""
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = zip_feed(MINI_FEED, Path(tmp) / 'mini.zip', prefix='gtfs/')
            with GtfsFeed(zip_path) as feed:
                self.assertTrue(feed.has('stops.txt'))
                self.assertFalse(feed.has('calendar.txt'))
                self.assertIn('stop_lat', feed.header('stops.txt'))
                self.assertTrue(validate_feed(feed).is_valid)
                network = load_network(feed)
                records = list(feed.iter_stop_times())
        self.assertEqual(len(network.trips), 3)
        self.assertEqual(records, list(iter_stop_times(MINI_FEED / 'stop_times.txt')))

    def test_zip_closed_after_exception_inside_with(self):
        """Межовий: виняток у тілі with не ковтається, а архів після нього закритий."""
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = zip_feed(MINI_FEED, Path(tmp) / 'mini.zip')
            feed = GtfsFeed(zip_path)
            with self.assertRaises(RuntimeError):
                with feed:
                    archive = feed._zip
                    raise RuntimeError("збій під час читання")
            self.assertIsNone(feed._zip)
            self.assertIsNone(archive.fp)
            # поза with zip читати не можна
            with self.assertRaises(ScheduleError):
                feed.has('stops.txt')

    def test_missing_or_broken_feed_raises_schedule_error(self):
        """Помилкові дані: неіснуючий шлях і пошкоджений zip дають ScheduleError."""
        with self.assertRaises(ScheduleError):
            load_network('немає_такого_фіда.zip')
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / 'broken.zip'
            broken.write_text("це не zip", encoding='utf-8')
            with self.assertRaises(ScheduleError):
                with GtfsFeed(broken):
                    pass

    def test_calendar_parsed_into_network(self):
        """calendar.txt -> ServiceCalendar: будні та вихідні, невідомий service_id діє щодня."""
        feed = dict(FEED)
        feed['calendar.txt'] = ("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday\n"
                                "weekday,1,1,1,1,1,0,0\n"
                                "weekend,0,0,0,0,0,1,1\n")
        with tempfile.TemporaryDirectory() as folder:
            for name, content in feed.items():
                Path(folder, name).write_text(content, encoding='utf-8')
            network = load_network(folder)

        self.assertEqual(network.calendar.days, {'weekday': {0, 1, 2, 3, 4}, 'weekend': {5, 6}})
        self.assertTrue(network.calendar.is_active('weekday', 0))
        self.assertFalse(network.calendar.is_active('weekday', 6))
        self.assertTrue(network.calendar.is_active('невідомий', 6))

    def test_calendar_missing_column_raises(self):
        """Помилкові дані: у calendar.txt немає колонки дня тижня -> ScheduleError."""
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'calendar.txt').write_text("service_id,monday\nweekday,1\n", encoding='utf-8')
            with self.assertRaises(ScheduleError):
                load_calendar(GtfsFeed(folder))

    @unittest.skipUnless((KYIV_FEED / 'calendar.txt').exists(), "немає київського фіда")
    def test_kyiv_calendar_weekday_vs_sunday(self):
        """На київському фіді: 13 711 рейсів у понеділок і 10 682 у неділю."""
        feed = GtfsFeed(KYIV_FEED)
        calendar = load_calendar(feed)
        services = [row['service_id'] for row in feed.rows('trips.txt')]
        self.assertEqual(sum(calendar.is_active(s, 0) for s in services), 13711)
        self.assertEqual(sum(calendar.is_active(s, 6) for s in services), 10682)


class TestRadialRingBuilder(unittest.TestCase):
    def test_exact_stop_count_and_connectivity(self):
        network = RadialRingBuilder().stops(100).headway(60).build()
        self.assertEqual(len(network.stops), 100)
        self.assertEqual(len(network.routes), 10)
        self.assertIn("C", network)
        self.assertTrue(math.isfinite(network_diameter(network)))

    def test_ring_trips_run_both_directions_at_configured_intervals(self):
        network = RadialRingBuilder().stops(14).spokes(4).ring_routes(2).headway(30).build()
        self.assertEqual(len(network.routes), 6)
        self.assertEqual(set(network.routes), {"spoke0", "spoke1", "spoke2", "spoke3", "ring1", "ring3"})
        outward = network.trips["ring1_0_360"]
        inward = network.trips["ring1_1_360"]
        forward_stops = [stop_id for stop_id, _, _ in outward.stop_times]
        self.assertEqual(forward_stops[0], forward_stops[-1])
        self.assertEqual([stop_id for stop_id, _, _ in inward.stop_times], forward_stops[::-1])
        self.assertEqual((outward.direction_id, inward.direction_id), (0, 1))
        self.assertEqual(network.trips["ring1_1_390"].start_time - inward.start_time, 30)

    def test_invalid_geometry_or_headway(self):
        for builder in (RadialRingBuilder().stops(3), RadialRingBuilder().spokes(0),
                        RadialRingBuilder().ring_routes(4), RadialRingBuilder().headway(0)):
            with self.subTest(builder=builder), self.assertRaises(ValueError):
                builder.build()


class TestNetworkExport(unittest.TestCase):
    def setUp(self):
        self.network = RadialRingBuilder().headway(120).build()
        self.network.timezone = "Europe/Kyiv"
        self.network.stops["C"].name = 'Центр, "Майдан"'
        self.network.calendar.days["night"] = {5, 6}
        route = self.network.routes["spoke0"]
        self.network.add_trip(Trip("night", route, 1470, "night", [
            (route.stops[1], 1470, 1470), ("C", 1480, 1480),
        ], direction_id=1))

    def test_csv_roundtrip_through_gtfs_loader(self):
        with tempfile.TemporaryDirectory() as folder:
            feed = Path(folder) / "export"
            export_network(self.network, "csv", feed)
            self.assertIn("24:30:00", (feed / "stop_times.txt").read_text(encoding="utf-8"))
            restored = load_network(feed, strict_validation=True)

        self.assertEqual(network_to_dict(restored), network_to_dict(self.network))
        self.assertEqual(restored.edges, self.network.edges)

    def test_json_roundtrip_through_domain_contract(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "network.json"
            export_network(self.network, "json", output)
            content = output.read_text(encoding="utf-8")

        self.assertIn("Майдан", content)
        restored = network_from_dict(json.loads(content))
        self.assertEqual(network_to_dict(restored), network_to_dict(self.network))
        self.assertEqual(restored.edges, self.network.edges)

    def test_failed_csv_overwrite_restores_previous_feed(self):
        with tempfile.TemporaryDirectory() as folder:
            feed = Path(folder) / "export"
            export_network(self.network, "csv", feed)
            original = {table.name: table.read_bytes() for table in feed.iterdir()}
            changed = RadialRingBuilder().stops(14).spokes(4).ring_routes(1).headway(60).build()
            changed.calendar.days["extra"] = {6}
            replace_file = Path.replace
            attempts = 0

            def fail_after_first_table(source, target):
                nonlocal attempts
                if Path(target).parent == feed:
                    attempts += 1
                    if attempts == 2:
                        raise PermissionError("Файл зайнятий")
                return replace_file(source, target)

            with patch.object(Path, "replace", fail_after_first_table):
                with self.assertRaises(PermissionError):
                    export_network(changed, "csv", feed)

            self.assertEqual({table.name: table.read_bytes() for table in feed.iterdir()}, original)
            self.assertEqual(network_to_dict(load_network(feed)), network_to_dict(self.network))

    def test_exporter_registry_and_unknown_format(self):
        self.assertIsInstance(EXPORTERS["csv"], CsvExporter)
        self.assertIsInstance(EXPORTERS["json"], JsonExporter)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                export_network(self.network, "xml", folder)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_legacy_json_without_direction(self):
        payload = network_to_dict(self.network)
        for trip in payload["trips"]:
            trip.pop("direction_id")
        restored = network_from_dict(payload)
        self.assertEqual(restored.trips["night"].direction_id, 0)


if __name__ == '__main__':
    unittest.main()
