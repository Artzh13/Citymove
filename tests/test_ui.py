"""Тести графічного інтерфейсу (роль E): полотно, вибір зупинок, маршрут, анімація, точка входу."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError:  # pragma: no cover - залежить від встановленого Python
    raise unittest.SkipTest("tkinter не встановлено (Linux: sudo apt install python3-tk)")

from src.citymove import ui
from src.citymove.domain import Bus, Network, Route, ServiceCalendar, Stop, Tram, Trip
from src.citymove.infra import Settings
from src.citymove.ui import (JOURNEY_COLOR, MainWindow, NetworkCanvas, Paused, Playing,
                             SimulationClock, compute_trip_position, positions_at)
from tests.factories import make_walking_transfer_network
from src.citymove.ui.state import AppState
from src.citymove.ui.viewport import Viewport

MINI_FEED = str(Path(__file__).parent / "fixtures" / "mini_gtfs")


def build_simple_network() -> Network:
    """Три зупинки й два маршрути без рейсів (лише через add_* — контракт v2)."""
    net = Network()
    for stop in (Stop("s1", "Центральна", 50.4500, 30.5000),
                 Stop("s2", "Вокзальна", 50.4600, 30.5200),
                 Stop("s3", "Університет", 50.4700, 30.5400)):
        net.add_node(stop)
    net.add_route(Route("r1", "10", Bus(), ["s1", "s2", "s3"]))
    net.add_route(Route("r2", "3", Tram(), ["s2", "s3"]))
    return net


def build_routable_network() -> Network:
    """s1 -(автобус 10)-> s2 -(трамвай 3)-> s3; s4 ізольована."""
    net = Network()
    for sid, name, lat, lon in [
        ("s1", "Старт", 50.45, 30.50),
        ("s2", "Пересадка", 50.46, 30.52),
        ("s3", "Фініш", 50.47, 30.54),
        ("s4", "Ізольована", 50.48, 30.55),
    ]:
        net.add_node(Stop(sid, name, lat, lon))
    r1 = Route("r1", "10", Bus(), ["s1", "s2"])
    r2 = Route("r2", "3", Tram(), ["s2", "s3"])
    net.add_route(r1)
    net.add_route(r2)
    net.add_trip(Trip("t1", r1, 480, "w", [("s1", 480, 480), ("s2", 490, 490)]))
    net.add_trip(Trip("t2", r2, 495, "w", [("s2", 495, 495), ("s3", 505, 505)]))
    return net


class TkTestCase(unittest.TestCase):
    """Створює приховане кореневе вікно; без дисплея тест пропускається."""

    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
            self.root.withdraw()
        except tk.TclError:
            self.skipTest("Tkinter недоступний у даному середовищі (немає дисплея)")

    def tearDown(self) -> None:
        if getattr(self, "root", None):
            self.root.destroy()

    def make_window(self, network: Network | None, **kwargs) -> MainWindow:
        app = MainWindow(network=network, **kwargs)
        app.withdraw()
        self.addCleanup(app.destroy)
        return app


class TestNetworkCanvas(TkTestCase):
    """Полотно NetworkCanvas: відмальовування, масштаб, панорама, фільтри."""

    def setUp(self) -> None:
        super().setUp()
        self.net = build_simple_network()

    def test_canvas_draw_network_stops_and_routes(self) -> None:
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        self.assertEqual(len(canvas.find_withtag("stop")), 3)
        self.assertEqual(len(canvas.find_withtag("route")), 2)
        self.assertEqual(len(canvas.find_withtag("stop_label")), 3)

    def test_canvas_init_empty_network(self) -> None:
        """Межовий випадок: порожня мережа показує повідомлення замість карти."""
        canvas = NetworkCanvas(self.root, network=Network(), width=500, height=400)
        self.assertEqual(len(canvas.find_withtag("stop")), 0)
        self.assertEqual(len(canvas.find_withtag("route")), 0)
        self.assertEqual(len(canvas.find_withtag("empty_msg")), 1)

    def test_canvas_single_stop_network(self) -> None:
        """Межовий випадок: одна зупинка малюється в центрі полотна."""
        single = Network()
        single.add_node(Stop("s1", "Єдина", 50.0, 30.0))
        canvas = NetworkCanvas(self.root, network=single, width=400, height=300)
        self.assertEqual(len(canvas.find_withtag("stop")), 1)
        x, y = canvas.geo_to_canvas(30.0, 50.0)
        self.assertAlmostEqual(x, 200.0, delta=50.0)
        self.assertAlmostEqual(y, 150.0, delta=50.0)

    def test_zoom_scaling_and_invalid_factor(self) -> None:
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        initial_scale = canvas.scale
        canvas.zoom_in()
        self.assertGreater(canvas.scale, initial_scale)
        canvas.zoom_out()
        self.assertAlmostEqual(canvas.scale, initial_scale, places=5)
        for bad in (0.0, -1.5):
            with self.subTest(factor=bad), self.assertRaises(ValueError):
                canvas.zoom(bad)

    def test_zoom_keeps_point_under_cursor(self) -> None:
        """Інваріант масштабування: географічна точка під курсором не зсувається."""
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        cursor = (150.0, 120.0)
        lon, lat = canvas.canvas_to_geo(*cursor)
        canvas.zoom(1.7, *cursor)
        x, y = canvas.geo_to_canvas(lon, lat)
        self.assertAlmostEqual(x, cursor[0], places=6)
        self.assertAlmostEqual(y, cursor[1], places=6)

    def test_pan_offsets(self) -> None:
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        x0, y0 = canvas.geo_to_canvas(30.5000, 50.4500)
        canvas.pan(25.0, -15.0)
        self.assertEqual((canvas.offset_x, canvas.offset_y), (25.0, -15.0))
        x1, y1 = canvas.geo_to_canvas(30.5000, 50.4500)
        self.assertAlmostEqual(x1, x0 + 25.0)
        self.assertAlmostEqual(y1, y0 - 15.0)

    def test_toggle_labels(self) -> None:
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        self.assertTrue(canvas.show_labels)
        self.assertFalse(canvas.toggle_labels(False))
        for label_id in canvas.find_withtag("stop_label"):
            self.assertEqual(canvas.itemcget(label_id, "state"), tk.HIDDEN)
        self.assertTrue(canvas.toggle_labels(True))
        for label_id in canvas.find_withtag("stop_label"):
            self.assertEqual(canvas.itemcget(label_id, "state"), tk.NORMAL)

    def test_coordinate_roundtrip(self) -> None:
        canvas = NetworkCanvas(self.root, network=self.net, width=800, height=600)
        x, y = canvas.geo_to_canvas(30.5123, 50.4567)
        lon, lat = canvas.canvas_to_geo(x, y)
        self.assertAlmostEqual(lon, 30.5123, places=5)
        self.assertAlmostEqual(lat, 50.4567, places=5)

    def test_transport_filter(self) -> None:
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        self.assertEqual(len(canvas.find_withtag("route")), 2)
        canvas.set_transport_filter({"Трамвай"})
        self.assertEqual(len(canvas.find_withtag("route")), 1)
        canvas.set_transport_filter(set())
        self.assertEqual(len(canvas.find_withtag("route")), 0)

    def test_selected_stop_highlights_its_routes(self) -> None:
        """Вибрана зупинка підсвічує всі маршрути, що через неї проходять."""
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        canvas.select_stop("s1")
        self.assertEqual(canvas.origin_stop_id, "s1")
        bus_line, = canvas.find_withtag("route_r1")
        tram_line, = canvas.find_withtag("route_r2")
        self.assertEqual(canvas.itemcget(bus_line, "fill"), ui.HIGHLIGHT_ROUTE_COLOR)
        self.assertNotEqual(canvas.itemcget(tram_line, "fill"), ui.HIGHLIGHT_ROUTE_COLOR)

    def test_find_stop_at_returns_nearest_stop(self) -> None:
        """Клік між двома близькими зупинками вибирає найближчу, а не першу знайдену."""
        net = Network()
        net.add_node(Stop("a", "A", 50.0, 30.0))
        net.add_node(Stop("b", "B", 50.0, 30.00002))
        net.add_node(Stop("far", "Далека", 50.1, 30.1))
        canvas = NetworkCanvas(self.root, network=net, width=600, height=400)
        xa, ya = canvas.geo_to_canvas(30.0, 50.0)
        xb, yb = canvas.geo_to_canvas(30.00002, 50.0)
        self.assertEqual(canvas._find_stop_at(xb + 0.2, yb).stop_id, "b")
        self.assertEqual(canvas._find_stop_at(xa - 0.2, ya).stop_id, "a")
        self.assertIsNone(canvas._find_stop_at(xa + 100, ya + 100))


class TestMapModel(unittest.TestCase):
    def test_zoom_keeps_the_geographic_point_under_the_cursor(self) -> None:
        viewport = Viewport(700, 500)
        viewport.set_bounds(build_simple_network())
        viewport.fit(700, 500)
        x, y = viewport.to_screen(30.5, 50.45)
        viewport.zoom_at(1.7, x, y)
        self.assertAlmostEqual(viewport.to_geo(x, y)[0], 30.5)
        self.assertAlmostEqual(viewport.to_geo(x, y)[1], 50.45)

    def test_selection_events_follow_start_destination_and_new_start(self) -> None:
        state = AppState()
        observed = []
        state.subscribe("selection", lambda stop_id: observed.append(
            (stop_id, state.origin, state.destination)
        ))
        for stop_id in ("A", "B", "C"):
            state.select(stop_id)
        self.assertEqual(observed, [("A", "A", None), ("B", "A", "B"), ("C", "C", None)])


class TestRouteSelection(TkTestCase):
    """Вибір пари зупинок, підсвічування шляху, кеш шляхів, день тижня."""

    def test_pair_selection_highlights_shortest_path(self) -> None:
        canvas = NetworkCanvas(self.root, network=build_routable_network(), width=600, height=400)
        self.assertIsNone(canvas.select_stop("s1"))
        self.assertEqual(canvas.origin_stop_id, "s1")
        self.assertIsNone(canvas.destination_stop_id)

        journey = canvas.select_stop("s3")
        self.assertEqual(canvas.destination_stop_id, "s3")
        self.assertEqual(journey.arrival, 505.0)
        self.assertEqual(journey.transfers, 1)
        leg_items = canvas.find_withtag("journey_leg")
        self.assertEqual(len(leg_items), 2)
        self.assertEqual(canvas.itemcget(leg_items[0], "fill"), JOURNEY_COLOR)

    def test_third_click_resets_and_clear_route(self) -> None:
        canvas = NetworkCanvas(self.root, network=build_routable_network(), width=600, height=400)
        canvas.select_stop("s1")
        canvas.select_stop("s3")
        self.assertEqual(len(canvas.find_withtag("journey_leg")), 2)

        canvas.select_stop("s2")
        self.assertEqual(canvas.origin_stop_id, "s2")
        self.assertIsNone(canvas.destination_stop_id)
        self.assertIsNone(canvas.current_journey)
        self.assertEqual(len(canvas.find_withtag("journey_leg")), 0)

        canvas.select_stop("s3")
        canvas.clear_route()
        self.assertIsNone(canvas.origin_stop_id)
        self.assertIsNone(canvas.destination_stop_id)
        self.assertEqual(len(canvas.find_withtag("journey_leg")), 0)

    def test_mouse_click_selects_stop_and_empty_click_clears(self) -> None:
        """Клік мишею (без перетягування) по зупинці вибирає її, клік у порожнє місце — скидає."""
        canvas = NetworkCanvas(self.root, network=build_routable_network(), width=600, height=400)
        x, y = canvas.geo_to_canvas(30.50, 50.45)
        click = SimpleNamespace(x=x, y=y)
        canvas._on_mouse_down(click)
        canvas._on_mouse_up(click)
        self.assertEqual(canvas.origin_stop_id, "s1")

        empty = SimpleNamespace(x=x + 150, y=y - 150)
        canvas._on_mouse_down(empty)
        canvas._on_mouse_up(empty)
        self.assertIsNone(canvas.origin_stop_id)

    def test_drag_does_not_select_stop(self) -> None:
        """Межовий випадок: перетягування, що почалося на зупинці, не вибирає її."""
        canvas = NetworkCanvas(self.root, network=build_routable_network(), width=600, height=400)
        x, y = canvas.geo_to_canvas(30.50, 50.45)
        canvas._on_mouse_down(SimpleNamespace(x=x, y=y))
        canvas._on_drag_motion(SimpleNamespace(x=x + 40, y=y))
        canvas._on_mouse_up(SimpleNamespace(x=x + 40, y=y))
        self.assertIsNone(canvas.origin_stop_id)
        self.assertEqual(canvas.offset_x, 40.0)

    def test_route_search_is_memoized(self) -> None:
        """@memoize: однаковий запит не запускає пошук удруге; інший час — запускає."""
        canvas = NetworkCanvas(self.root, network=build_routable_network(), width=600, height=400)
        with patch.object(canvas._router, "journey", wraps=canvas._router.journey) as journey:
            canvas.find_route("s1", "s3")
            canvas.find_route("s1", "s3")
            self.assertEqual(journey.call_count, 1)
            canvas.find_route("s1", "s3", departure_time=470.0)
            self.assertEqual(journey.call_count, 2)
        self.assertEqual(canvas._cached_journey.cache_info()["hits"], 1)

        canvas.set_network(build_routable_network())
        self.assertEqual(canvas._cached_journey.cache_info()["size"], 0)

    def test_cached_route_updates_after_a_trip_is_added(self) -> None:
        network = make_walking_transfer_network()
        canvas = NetworkCanvas(self.root, network=network, max_walk_m=200)
        self.assertEqual(canvas.find_route("A", "D", 480).arrival, 505)

        network.add_trip(Trip("fast", network.routes["t2"], 491, "daily", [
            ("C", 491, 491), ("D", 496, 496),
        ]))

        self.assertEqual(canvas.find_route("A", "D", 480).arrival, 496)

    def test_weekday_filters_route_search_and_vehicles(self) -> None:
        """Рейс лише по неділях: у понеділок шляху й транспорту немає, у неділю — є."""
        net = build_routable_network()
        net.calendar = ServiceCalendar({"w": {6}})
        canvas = NetworkCanvas(self.root, network=net, width=600, height=400)
        canvas.set_sim_time(485.0)
        self.assertEqual(canvas.weekday, 0)
        self.assertEqual(len(canvas.find_withtag("vehicle")), 0)
        self.assertIsNone(canvas.find_route("s1", "s3"))
        self.assertIsNotNone(canvas.route_error)

        canvas.set_weekday(6)  # шлях перебудовується автоматично
        self.assertIsNotNone(canvas.current_journey)
        self.assertEqual(canvas.current_journey.arrival, 505.0)
        self.assertEqual(len(canvas.find_withtag("vehicle_t1")), 1)

    def test_set_weekday_rejects_invalid_values(self) -> None:
        """Межовий випадок: день поза 0..6 відхиляється."""
        canvas = NetworkCanvas(self.root, network=build_routable_network(), width=600, height=400)
        for bad in (-1, 7, 2.5, True):
            with self.subTest(day=bad), self.assertRaises(ValueError):
                canvas.set_weekday(bad)
        self.assertEqual(canvas.weekday, 0)


class TestMainWindow(TkTestCase):
    """Головне вікно: бічна панель, рядок стану, керування часом, днем і анімацією."""

    def test_main_window_creation(self) -> None:
        app = self.make_window(build_simple_network())
        self.assertEqual(len(app.canvas.find_withtag("stop")), 3)
        self.assertIn("Зупинок: 3", app.status.cget("text"))

    def test_stop_click_lists_routes_grouped_by_transport(self) -> None:
        """Клік по зупинці — перелік маршрутів у бічній панелі з правильними назвами груп."""
        app = self.make_window(build_simple_network())
        app.canvas.select_stop("s2")
        text = app.info_text.get("1.0", tk.END)
        self.assertIn("Вокзальна", text)
        self.assertIn("Маршрути (2)", text)
        self.assertIn("Автобуси:\n   10", text)
        self.assertIn("Трамваї:\n   3", text)
        self.assertNotIn("Трамвайи", text)

    def test_unreachable_pair_sets_route_error(self) -> None:
        """Межовий випадок: недосяжна зупинка — повідомлення в панелі, GUI не падає."""
        app = self.make_window(build_routable_network())
        app.canvas.select_stop("s1")
        self.assertIsNone(app.canvas.select_stop("s4"))
        self.assertEqual(app.canvas.origin_stop_id, "s1")
        self.assertIsNotNone(app.canvas.route_error)
        self.assertEqual(len(app.canvas.find_withtag("journey_leg")), 0)
        self.assertIn("Маршрут не знайдено", app.status.cget("text"))
        self.assertIn("❌", app.info_text.get("1.0", tk.END))

    def test_main_window_displays_journey_details(self) -> None:
        app = self.make_window(build_routable_network())
        app.canvas.select_stop("s1")
        app.canvas.select_stop("s3")
        text = app.info_text.get("1.0", tk.END)
        self.assertIn("Ділянки поїздки", text)
        self.assertIn("Прибуття: 08:25", text)
        self.assertIn("Пересадок: 1", text)
        self.assertIn("Автобус №10", text)
        self.assertIn("Трамвай №3", text)

    def test_walking_leg_is_drawn_as_dashes_and_shown_in_details(self) -> None:
        app = self.make_window(make_walking_transfer_network(), max_walk_m=200)
        app.canvas.select_stop("A")
        journey = app.canvas.select_stop("D")
        self.assertEqual(journey.transfers, 1)
        item, = app.canvas.find_withtag("journey_leg_1")
        self.assertTrue(app.canvas.itemcget(item, "dash"))
        self.assertIn("Пішки", app.info_text.get("1.0", tk.END))

    def test_apply_time_updates_search_and_simulation(self) -> None:
        """Новий час з поля перебудовує вибраний шлях; дозволено GTFS-час після опівночі."""
        app = self.make_window(build_routable_network())
        app.canvas.select_stop("s1")
        app.canvas.select_stop("s3")
        app._time_var.set("08:05")
        app._apply_time()
        self.assertEqual(app.canvas.departure_time, 485.0)
        self.assertEqual(app.canvas.sim_time, 485.0)
        self.assertIsNone(app.canvas.current_journey)  # рейс о 08:00 уже пішов

        app._time_var.set("25:10")
        app._apply_time()
        self.assertEqual(app.canvas.departure_time, 1510.0)

    def test_apply_time_rejects_bad_input(self) -> None:
        """Межовий випадок: некоректний час не змінює стан і показує помилку."""
        app = self.make_window(build_routable_network())
        for bad in ("8", "08:60", "abc", "-1:00", ""):
            with self.subTest(value=bad):
                app._time_var.set(bad)
                app._apply_time()
                self.assertEqual(app.canvas.departure_time, 480.0)
                self.assertIn("Помилка", app.status.cget("text"))

    def test_weekday_selector_and_midnight_label(self) -> None:
        """Список «День» змінює день симуляції, а після опівночі показує наступний день."""
        app = self.make_window(build_routable_network())
        app._weekday_var.set("Нд")
        app._on_weekday_change()
        self.assertEqual(app.canvas.weekday, 6)
        app.canvas.set_sim_time(1440 + 10)
        self.assertEqual(app.canvas.weekday, 0)
        self.assertEqual(app._weekday_var.get(), "Пн")

    def test_main_window_animation_controls(self) -> None:
        app = self.make_window(build_routable_network())
        self.assertIn("Пуск", app.btn_play_pause.cget("text"))
        app._toggle_animation()
        self.assertTrue(app.canvas.animation_running)
        self.assertIn("Пауза", app.btn_play_pause.cget("text"))

        app._on_speed_change("12.5")
        self.assertAlmostEqual(app.canvas.animation_speed, 12.5, places=2)
        self.assertIn("12.5", app._speed_label.cget("text"))

        app._toggle_animation()
        self.assertFalse(app.canvas.animation_running)
        self.assertIn("Пуск", app.btn_play_pause.cget("text"))

    def test_create_window_takes_parameters_from_settings(self) -> None:
        """Штраф за пересадку й параметри ходьби в GUI беруться з Settings (config.json)."""
        settings = Settings(transfer_penalty_min=12, max_walking_distance_m=300,
                            walking_speed_kmh=5)
        app = ui.create_window(build_routable_network(), settings)
        app.withdraw()
        self.addCleanup(app.destroy)
        self.assertEqual(app.canvas.transfer_penalty, 12.0)
        self.assertEqual(app.canvas._router.max_walk_m, 300.0)
        self.assertEqual(app.canvas._router.walk_kmh, 5.0)


class TestAnimationOnCanvas(TkTestCase):
    """Рух транспорту на полотні."""

    def test_draw_vehicles_respects_sim_time_and_filter(self) -> None:
        canvas = NetworkCanvas(self.root, network=build_routable_network(), width=600, height=400)
        canvas.set_sim_time(485.0)  # активний лише t1 (автобус)
        self.assertEqual(len(canvas.find_withtag("vehicle")), 1)
        self.assertEqual(len(canvas.find_withtag("vehicle_t1")), 1)
        canvas.set_transport_filter({"Трамвай"})
        self.assertEqual(len(canvas.find_withtag("vehicle")), 0)
        canvas.set_sim_time(470.0)  # до початку руху
        self.assertEqual(len(canvas.find_withtag("vehicle")), 0)

    def test_vehicle_marker_is_moved_not_recreated(self) -> None:
        """Маркер рейсу між тіками рухається через coords, а не створюється заново."""
        canvas = NetworkCanvas(self.root, network=build_routable_network(), width=600, height=400)
        canvas.set_sim_time(482.0)
        item, = canvas.find_withtag("vehicle_t1")
        x_before = canvas.coords(item)[0]
        canvas.set_sim_time(488.0)
        self.assertEqual(canvas.find_withtag("vehicle_t1"), (item,))
        self.assertGreater(canvas.coords(item)[0], x_before)

    def test_animation_start_pause_step_and_speed_error(self) -> None:
        canvas = NetworkCanvas(self.root, network=build_routable_network(), width=600, height=400)
        canvas.set_sim_time(480.0)
        canvas.set_animation_speed(10.0)
        canvas.start_animation()
        self.assertTrue(canvas.animation_running)
        self.assertIsNotNone(canvas._animation_job)
        canvas.step_animation()  # +10.0 * (100 / 1000) = +1.0 хв
        self.assertAlmostEqual(canvas.sim_time, 481.0, places=4)
        canvas.pause_animation()
        self.assertFalse(canvas.animation_running)
        self.assertIsNone(canvas._animation_job)
        with self.assertRaises(ValueError):
            canvas.set_animation_speed(0.0)


class TestSimulationClock(unittest.TestCase):
    """Годинник симуляції (State + Observer) без вікна: root замінено на Mock."""

    def setUp(self) -> None:
        self.root = Mock()
        self.clock = SimulationClock(self.root, start=480, speed=5.0)

    def test_paused_tick(self) -> None:
        self.clock.state.tick(self.clock, 1.0)
        self.assertEqual(self.clock.time, 480)

    def test_playing_tick(self) -> None:
        self.clock.toggle()
        self.clock.state.tick(self.clock, 2.0)
        self.assertEqual(self.clock.time, 490)

    def test_toggle_state_schedules_and_cancels_timer(self) -> None:
        self.assertIsInstance(self.clock.state, Paused)
        self.clock.toggle()
        self.assertIsInstance(self.clock.state, Playing)
        self.root.after.assert_called_once_with(100, self.clock._loop)
        self.clock.toggle()
        self.assertIsInstance(self.clock.state, Paused)
        self.root.after_cancel.assert_called_once()

    def test_loop_reschedules_only_while_playing(self) -> None:
        self.clock.toggle()
        self.root.after.reset_mock()
        self.clock._loop()
        self.assertAlmostEqual(self.clock.time, 480.5)
        self.root.after.assert_called_once()
        self.clock.toggle()
        self.root.after.reset_mock()
        self.clock._loop()
        self.root.after.assert_not_called()

    def test_state_notification(self) -> None:
        callback = Mock()
        self.clock.subscribe("state", callback)
        self.clock.toggle()
        callback.assert_called_once_with(self.clock.state)

    def test_tick_notification(self) -> None:
        callback = Mock()
        self.clock.subscribe("tick", callback)
        self.clock.set_time(500)
        callback.assert_called_once_with(500)

    def test_midnight_transition(self) -> None:
        self.clock.set_time(1470)
        self.assertEqual(self.clock.time, 30)
        self.assertEqual(self.clock.weekday, 1)

    def test_invalid_speed(self) -> None:
        """Межовий випадок: нульова, від'ємна й нескінченна швидкість відхиляються."""
        for bad in (0, -1, float("inf"), float("nan")):
            with self.subTest(speed=bad), self.assertRaises(ValueError):
                self.clock.set_speed(bad)
        self.assertEqual(self.clock.speed, 5.0)


class TestPositionsAt(unittest.TestCase):
    """Координати активних рейсів без GUI."""

    def setUp(self) -> None:
        self.net = build_routable_network()

    def test_compute_trip_position_interpolation_and_bounds(self) -> None:
        trip = self.net.trips["t1"]  # s1 (50.45, 30.50) о 480 -> s2 (50.46, 30.52) о 490
        lon, lat = compute_trip_position(trip, 485.0, self.net.stops)
        self.assertAlmostEqual(lon, 30.51, places=4)
        self.assertAlmostEqual(lat, 50.455, places=4)
        self.assertIsNone(compute_trip_position(trip, 479.0, self.net.stops))
        self.assertIsNone(compute_trip_position(trip, 491.0, self.net.stops))

    def test_midpoint(self) -> None:
        positions = list(positions_at(self.net, 485, 0))
        self.assertEqual(len(positions), 1)
        trip, (lon, lat) = positions[0]
        self.assertEqual(trip.trip_id, "t1")
        self.assertAlmostEqual(lon, 30.51)
        self.assertAlmostEqual(lat, 50.455)

    def test_before_departure(self) -> None:
        self.assertEqual(list(positions_at(self.net, 479, 0)), [])

    def test_night_trip_of_previous_day_is_active_after_midnight(self) -> None:
        """Рейс понеділка о 24:05 (1445 хв) їде у вівторок о 00:05, але не в понеділок о 00:05."""
        net = Network()
        net.add_node(Stop("a", "A", 50.0, 30.0))
        net.add_node(Stop("b", "B", 50.0, 30.1))
        route = Route("n", "N1", Bus(), ["a", "b"])
        net.add_route(route)
        net.add_trip(Trip("night", route, 1440, "mon", [("a", 1440, 1440), ("b", 1450, 1450)]))
        net.calendar = ServiceCalendar({"mon": {0}})
        self.assertEqual([t.trip_id for t, _ in positions_at(net, 5, 1)], ["night"])
        self.assertEqual(list(positions_at(net, 5, 0)), [])


class TestUiEntryPoint(unittest.TestCase):
    """Точка входу ``python -m src.citymove.ui`` без відкриття вікна."""

    def test_main_loads_feed_and_runs_gui(self) -> None:
        with patch("src.citymove.ui.app.run_gui") as run_gui, \
                patch("src.citymove.ui.app.setup_logging") as setup:
            code = ui.main(["--feed", MINI_FEED])
        self.assertEqual(code, 0)
        service, settings = run_gui.call_args.args
        self.assertEqual(len(service.network.stops), 4)
        self.assertIsInstance(settings, Settings)
        setup.assert_called_once_with(settings.log_level)

    def test_main_with_missing_feed_returns_error(self) -> None:
        """Межовий випадок: неіснуючий фід — код 1 і повідомлення, вікно не відкривається."""
        with patch("src.citymove.ui.app.run_gui") as run_gui, \
                patch("src.citymove.ui.app.setup_logging"), \
                patch("sys.stderr") as stderr:
            code = ui.main(["--feed", "немає_такого_фіда"])
        self.assertEqual(code, 1)
        run_gui.assert_not_called()
        self.assertTrue(stderr.write.called)


if __name__ == "__main__":
    unittest.main()
