"""Тести CLI (patern Command) та інфраструктури: Settings, логування, декоратори (роль E)."""

import argparse
import contextlib
import importlib.util
import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.citymove import cli
from src.citymove.cli import (COMMANDS, CONFIG, DEFAULT_FEED, DEFAULT_PENALTY, GuiCommand,
                              RouteCommand, create_parser, format_time, main, parse_time)
from src.citymove.domain import PathNotFoundError, StopNotFoundError
from src.citymove.infra import (Settings, load_config, log_call, logger, memoize, setup_logging,
                                timed)
from tests.factories import make_walking_transfer_network

ROOT = Path(__file__).resolve().parents[1]
MINI_FEED = str(Path(__file__).parent / "fixtures" / "mini_gtfs")
HAS_TK = importlib.util.find_spec("tkinter") is not None


class LogsEnabledMixin:
    """Вмикає логування на час тесту, навіть якщо запускач тестів його вимкнув (logging.disable)."""

    def setUp(self) -> None:
        super().setUp()
        previous = logging.root.manager.disable
        logging.disable(logging.NOTSET)
        self.addCleanup(logging.disable, previous)


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Запускає main() і повертає (код виходу, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TestCityMoveCLI(unittest.TestCase):
    """Розбір аргументів командного рядка."""

    def setUp(self) -> None:
        self.parser = create_parser()

    def test_route_arguments_parsing(self) -> None:
        args = self.parser.parse_args(["route", "--from", "Політехніка", "--to", "Центр",
                                       "--time", "09:00"])
        self.assertEqual(args.command, "route")
        self.assertEqual((args.from_stop, args.to_stop, args.time), ("Політехніка", "Центр", 540.0))
        self.assertFalse(args.walk)

    def test_stats_arguments_parsing(self) -> None:
        args = self.parser.parse_args(["stats", "--feed", "data/gtfs_kyiv.zip", "--top", "3"])
        self.assertEqual((args.command, args.feed, args.top), ("stats", "data/gtfs_kyiv.zip", 3))

    def test_stats_top_must_be_positive(self) -> None:
        """Межовий випадок: --top 0 або не число відхиляється ще на етапі розбору."""
        for bad in ("0", "-2", "п'ять"):
            with self.subTest(top=bad), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                self.parser.parse_args(["stats", "--top", bad])

    def test_route_missing_required_argument_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.parser.parse_args(["route", "--from", "Політехніка", "--time", "09:00"])

    def test_route_defaults_come_from_settings(self) -> None:
        """--feed і --penalty за замовчуванням беруться з config.json через Settings."""
        args = self.parser.parse_args(["route", "--from", "A", "--to", "B", "--time", "09:00"])
        self.assertEqual(args.feed, DEFAULT_FEED)
        self.assertEqual(args.penalty, DEFAULT_PENALTY)
        self.assertEqual(DEFAULT_FEED, CONFIG["default_feed_path"])
        self.assertEqual(DEFAULT_PENALTY, float(CONFIG["transfer_penalty_min"]))
        self.assertTrue((ROOT / DEFAULT_FEED).exists())

    def test_parser_uses_given_settings(self) -> None:
        parser = create_parser(Settings(transfer_penalty_min=9, default_feed_path="feeds/x"))
        args = parser.parse_args(["route", "--from", "A", "--to", "B", "--time", "09:00"])
        self.assertEqual((args.penalty, args.feed), (9.0, "feeds/x"))

    def test_draw_arguments_parsing(self) -> None:
        args = self.parser.parse_args(["draw", "--out", "map.png"])
        self.assertEqual((args.command, args.out), ("draw", "map.png"))

    def test_route_invalid_time_format(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.parser.parse_args(["route", "--from", "A", "--to", "B", "--time", "invalid_time"])


class TestCommandPattern(unittest.TestCase):
    """Патерн Command: кожна підкоманда — клас із COMMANDS."""

    def test_parser_contains_every_command(self) -> None:
        names = {cmd.name for cmd in COMMANDS}
        self.assertEqual(names, {"route", "stats", "draw", "export", "gui"})
        parser = create_parser()
        for name in names:
            with self.subTest(command=name), contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaises(SystemExit) as ctx:
                parser.parse_args([name, "--help"])
            self.assertEqual(ctx.exception.code, 0)

    def test_handler_is_command_object(self) -> None:
        args = create_parser().parse_args(["route", "--from", "A", "--to", "B", "--time", "08:00"])
        self.assertIsInstance(args.handler, RouteCommand)
        self.assertEqual(args.command, "route")

    def test_unknown_command_exits_with_code_2(self) -> None:
        """Межовий випадок: невідома підкоманда — код 2 від argparse."""
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            main(["fly"])
        self.assertEqual(ctx.exception.code, 2)


class TestTimeHelpers(unittest.TestCase):

    def test_parse_time_valid(self) -> None:
        self.assertEqual(parse_time("07:55"), 475.0)
        self.assertEqual(parse_time("25:10"), 1510.0)

    def test_parse_time_invalid(self) -> None:
        """Межові та некоректні значення часу."""
        for bad in ("9", "aa:bb", "09:60", "-1:00"):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                parse_time(bad)

    def test_format_time(self) -> None:
        self.assertEqual(format_time(520), "08:40")
        self.assertEqual(format_time(1510), "25:10")


class TestCliEndToEnd(unittest.TestCase):
    """Наскрізні тести команд на мініатюрному фіді tests/fixtures/mini_gtfs."""

    def test_route_with_transfer(self) -> None:
        """Вокзал -> Парк о 07:55: автобус до Площі, пересадка на трамвай, прибуття 08:40."""
        code, out, _ = run_cli("route", "--feed", MINI_FEED, "--from", "Вокзал", "--to", "D",
                               "--time", "07:55")
        self.assertEqual(code, 0)
        self.assertIn("Автобус №1: Вокзал (08:00) -> Площа (08:20)", out)
        self.assertIn("Трамвай №2: Площа (08:30) -> Парк (08:40)", out)
        self.assertIn("Прибуття:        08:40", out)
        self.assertIn("Пересадок:       1", out)

    def test_route_walk_flag_prints_walking_leg(self) -> None:
        with patch("src.citymove.service.load_network", return_value=make_walking_transfer_network()):
            code, output, errors = run_cli("route", "--from", "A", "--to", "D", "--time", "08:00",
                                           "--walk")
        self.assertEqual(code, 0, errors)
        self.assertIn("Пішки", output)

    def test_route_without_walk_flag_does_not_walk(self) -> None:
        """Без --walk пішохідних переходів немає, тож рейси t1 і t2 не зшиваються."""
        with patch("src.citymove.service.load_network", return_value=make_walking_transfer_network()):
            code, _, err = run_cli("route", "--from", "A", "--to", "D", "--time", "08:00")
        self.assertEqual(code, 1)
        self.assertIn("Помилка", err)

    def test_route_unknown_stop_returns_error(self) -> None:
        code, _, err = run_cli("route", "--feed", MINI_FEED, "--from", "A", "--to", "Неіснуюча",
                               "--time", "08:00")
        self.assertEqual(code, 1)
        self.assertIn("Неіснуюча", err)

    def test_route_unreachable_returns_error(self) -> None:
        """Після останнього рейсу шляху немає."""
        code, _, err = run_cli("route", "--feed", MINI_FEED, "--from", "A", "--to", "D",
                               "--time", "23:00")
        self.assertEqual(code, 1)
        self.assertIn("Не вдалося знайти маршрут", err)

    def test_route_bad_time_exits(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["route", "--feed", MINI_FEED, "--from", "A", "--to", "D", "--time", "8 ранку"])

    def test_stats(self) -> None:
        code, out, _ = run_cli("stats", "--feed", MINI_FEED)
        self.assertEqual(code, 0)
        self.assertIn("Усього зупинок:   4", out)
        self.assertIn("Усього рейсів:    3", out)
        self.assertIn("Europe/Kyiv", out)

    def test_stats_missing_feed(self) -> None:
        code, _, err = run_cli("stats", "--feed", "немає_такої_папки")
        self.assertEqual(code, 1)
        self.assertIn("stops.txt", err)

    def test_draw_creates_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, "map.png")
            code, out, _ = run_cli("draw", "--feed", MINI_FEED, "--out", out_path)
            self.assertEqual(code, 0)
            self.assertGreater(os.path.getsize(out_path), 0)
            self.assertIn(out_path, out)

    def test_draw_uses_both_directions_of_trips(self) -> None:
        """Карта бере послідовності зупинок з рейсів обох напрямків, а не лише Route.stops."""
        network = make_walking_transfer_network()
        patterns = {tuple(stops) for _, stops in cli._route_patterns(network)}
        self.assertEqual(patterns, {("A", "B"), ("C", "D")})

    def test_export_command_json_and_csv(self) -> None:
        """Команда export пише мережу у JSON (контракт citymove-network) і CSV (GTFS)."""
        with tempfile.TemporaryDirectory() as tmp:
            json_out = Path(tmp) / "out.json"
            csv_out = Path(tmp) / "out_csv"
            code_json, _, _ = run_cli("export", "--fmt", "json", "--out", str(json_out),
                                      "--feed", MINI_FEED)
            code_csv, _, _ = run_cli("export", "--fmt", "csv", "--out", str(csv_out),
                                     "--feed", MINI_FEED)
            self.assertEqual((code_json, code_csv), (0, 0))
            data = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(data["format"], "citymove-network")
            self.assertTrue((csv_out / "stops.txt").exists())

    def test_export_unknown_format_exits(self) -> None:
        """Межовий випадок: формат поза списком EXPORTERS відхиляє argparse."""
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["export", "--fmt", "xml", "--out", "x.xml", "--feed", MINI_FEED])

    @unittest.skipUnless(HAS_TK, "tkinter не встановлено")
    def test_gui_command_opens_window_with_loaded_feed(self) -> None:
        with patch("src.citymove.ui.run_gui") as run_gui:
            code, _, _ = run_cli("gui", "--feed", MINI_FEED)
        self.assertEqual(code, 0)
        service, settings = run_gui.call_args.args
        self.assertEqual(len(service.network.stops), 4)
        self.assertIsInstance(settings, Settings)
        self.assertIsInstance(create_parser().parse_args(["gui"]).handler, GuiCommand)

    @unittest.skipUnless(HAS_TK, "tkinter не встановлено")
    def test_gui_command_with_missing_feed_returns_error(self) -> None:
        with patch("src.citymove.ui.run_gui") as run_gui:
            code, _, err = run_cli("gui", "--feed", "немає_такої_папки")
        self.assertEqual(code, 1)
        self.assertIn("Помилка", err)
        run_gui.assert_not_called()

    def test_gui_command_without_tkinter_reports_error(self) -> None:
        """Межовий випадок: без tkinter команда gui дає зрозуміле повідомлення й код 1."""
        with patch.dict(sys.modules, {"src.citymove.ui": None}):
            code, _, err = run_cli("gui", "--feed", MINI_FEED)
        self.assertEqual(code, 1)
        self.assertIn("tkinter", err)

    def test_module_runs_as_script(self) -> None:
        """``python -m src.citymove.cli`` працює як окремий процес і повертає код 0."""
        result = subprocess.run([sys.executable, "-X", "utf8", "-m", "src.citymove.cli", "stats",
                                 "--feed", MINI_FEED],
                                cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("СТАТИСТИКА МЕРЕЖІ", result.stdout)
        self.assertNotIn("[INFO]", result.stderr)  # INFO іде лише у файл журналу


class TestSettings(LogsEnabledMixin, unittest.TestCase):
    """Settings.load і load_config: однакова поведінка в усіх проблемних випадках."""

    def write(self, text: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "config.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_load_real_config(self) -> None:
        settings = Settings.load()
        data = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(settings.transfer_penalty_min, data["transfer_penalty_min"])
        self.assertEqual(settings.default_feed_path, data["default_feed_path"])
        self.assertTrue(settings.feed_path.is_absolute())

    def test_missing_file_gives_defaults(self) -> None:
        with self.assertLogs("citymove", level="WARNING"):
            settings = Settings.load(Path(tempfile.gettempdir()) / "немає_конфігу.json")
        self.assertEqual(settings, Settings())

    def test_broken_json_gives_defaults_not_empty_dict(self) -> None:
        """Межовий випадок: битий JSON дає ті самі значення, що й відсутній файл."""
        path = self.write("{ broken json")
        with self.assertLogs("citymove", level="ERROR"):
            settings = Settings.load(path)
        self.assertEqual(settings, Settings())
        with self.assertLogs("citymove", level="ERROR"):
            self.assertEqual(load_config(path)["transfer_penalty_min"], 5.0)

    def test_unknown_keys_ignored_and_bad_values_replaced(self) -> None:
        path = self.write(json.dumps({"transfer_penalty_min": 7, "walking_speed_kmh": -3,
                                      "log_level": "LOUD", "center": [50.0, 30.0],
                                      "colour": "red"}))
        with self.assertLogs("citymove", level="WARNING") as logs:
            settings = Settings.load(path)
        self.assertEqual(settings.transfer_penalty_min, 7)
        self.assertEqual(settings.walking_speed_kmh, Settings().walking_speed_kmh)
        self.assertEqual(settings.log_level, "INFO")
        self.assertEqual(settings.center, (50.0, 30.0))
        self.assertEqual(len(logs.records), 2)

    def test_invalid_settings_raise(self) -> None:
        for kwargs in ({"walking_speed_kmh": 0}, {"transfer_penalty_min": float("nan")},
                       {"max_walking_distance_m": "800"}, {"center": (1,)},
                       {"default_feed_path": ""}):
            with self.subTest(**{k: repr(v) for k, v in kwargs.items()}), \
                    self.assertRaises(ValueError):
                Settings(**kwargs)


class TestLogging(LogsEnabledMixin, unittest.TestCase):
    """setup_logging викликають лише точки входу; імпорт модулів файлів не створює."""

    def tearDown(self) -> None:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()
        logger.addHandler(logging.NullHandler())
        logger.setLevel(logging.NOTSET)
        logger.propagate = True

    def test_import_does_not_create_log_file(self) -> None:
        """Межовий випадок: імпорт infra, cli й ui у чистій папці не створює citymove.log."""
        with tempfile.TemporaryDirectory() as tmp:
            code = ("import sys; sys.path.insert(0, sys.argv[1]); "
                    "import src.citymove.infra, src.citymove.cli")
            subprocess.run([sys.executable, "-c", code, str(ROOT)], cwd=tmp, check=True)
            self.assertEqual(os.listdir(tmp), [])

    def test_setup_logging_file_and_console_levels(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)  # На Windows файл треба закрити в tearDown перед видаленням.
        log_file = Path(tmp.name) / "test.log"
        console = io.StringIO()
        with contextlib.redirect_stderr(console):
            setup_logging("DEBUG", log_file)
            setup_logging("INFO", log_file)  # повторний виклик не дублює обробники
            logger.debug("debug-повідомлення")
            logger.info("info-повідомлення")
            logger.warning("warning-повідомлення")
        for handler in logger.handlers:
            handler.flush()
        text = log_file.read_text(encoding="utf-8")
        self.assertEqual(len(logger.handlers), 2)
        self.assertNotIn("debug-повідомлення", text)
        self.assertEqual(text.count("info-повідомлення"), 1)
        self.assertIn("warning-повідомлення", console.getvalue())
        self.assertNotIn("info-повідомлення", console.getvalue())

    def test_setup_logging_rejects_unknown_level(self) -> None:
        with self.assertRaises(ValueError):
            setup_logging("LOUD", None)


class TestInfraDecorators(LogsEnabledMixin, unittest.TestCase):

    def test_timed_decorator_success_logs_duration(self) -> None:
        @timed
        def sample_func(x, y):
            return x + y

        with self.assertLogs("citymove", level="INFO") as logs:
            self.assertEqual(sample_func(2, 3), 5)
        self.assertIn("'sample_func' виконана за", logs.output[-1])

    def test_timed_decorator_raises_exception(self) -> None:
        @timed
        def failing_func():
            raise ValueError("Test error")

        with self.assertLogs("citymove", level="ERROR"), self.assertRaises(ValueError):
            failing_func()

    def test_log_call_decorator_success(self) -> None:
        @log_call
        def multiply(a, b):
            return a * b

        with self.assertLogs("citymove", level="INFO") as logs:
            self.assertEqual(multiply(4, 5), 20)
        self.assertIn("args=(4, 5)", logs.output[0])
        self.assertIn("Результат виконання 'multiply': 20", logs.output[1])

    def test_log_call_unexpected_error_has_traceback(self) -> None:
        @log_call
        def bad_func():
            raise ZeroDivisionError("Division by zero")

        with self.assertLogs("citymove", level="ERROR") as logs, \
                self.assertRaises(ZeroDivisionError):
            bad_func()
        self.assertIsNotNone(logs.records[-1].exc_info)

    def test_log_call_expected_error_is_warning_without_traceback(self) -> None:
        """Опечатка в назві зупинки — WARNING без traceback (очікувана помилка користувача)."""
        @log_call(expected=(StopNotFoundError, PathNotFoundError))
        def find(name):
            raise StopNotFoundError(name)

        with self.assertLogs("citymove", level="WARNING") as logs, \
                self.assertRaises(StopNotFoundError):
            find("Неіснуюча")
        record = logs.records[-1]
        self.assertEqual(record.levelno, logging.WARNING)
        self.assertIsNone(record.exc_info)

    def test_cli_logs_user_error_without_traceback(self) -> None:
        with self.assertLogs("citymove", level="WARNING") as logs:
            code, _, _ = run_cli("route", "--feed", MINI_FEED, "--from", "Неіснуюча", "--to", "D",
                                 "--time", "08:00")
        self.assertEqual(code, 1)
        self.assertTrue(all(r.levelno == logging.WARNING and r.exc_info is None
                            for r in logs.records))

    def test_memoize_decorator(self) -> None:
        call_count = 0

        @memoize
        def expensive_computation(x):
            nonlocal call_count
            call_count += 1
            return x * x

        self.assertEqual(expensive_computation(4), 16)
        self.assertEqual(expensive_computation(4), 16)
        self.assertEqual(call_count, 1)
        self.assertEqual(expensive_computation.cache_info()["hits"], 1)
        expensive_computation.cache_clear()
        expensive_computation(4)
        self.assertEqual(call_count, 2)

    def test_memoize_maxsize_evicts_least_recently_used(self) -> None:
        calls = []

        @memoize(maxsize=2)
        def square(x):
            calls.append(x)
            return x * x

        square(1), square(2), square(1), square(3)  # 2 — найдавніше використаний, витісняється
        square(1)
        self.assertEqual(calls, [1, 2, 3])
        square(2)
        self.assertEqual(calls, [1, 2, 3, 2])
        self.assertEqual(square.cache_info()["size"], 2)

    def test_memoize_unhashable_args_and_errors_are_not_cached(self) -> None:
        """Межовий випадок: нехешовані аргументи працюють без кешу, винятки не кешуються."""
        calls = []

        @memoize
        def total(values):
            calls.append(1)
            if not values:
                raise ValueError("порожньо")
            return sum(values)

        self.assertEqual(total([1, 2]), 3)
        self.assertEqual(total([1, 2]), 3)
        self.assertEqual(len(calls), 2)
        for _ in range(2):
            with self.assertRaises(ValueError):
                total(())
        self.assertEqual(len(calls), 4)

    def test_memoize_rejects_bad_maxsize(self) -> None:
        for bad in (0, -1, 1.5):
            with self.subTest(maxsize=bad), self.assertRaises(ValueError):
                memoize(maxsize=bad)(lambda x: x)


if __name__ == "__main__":
    unittest.main()
