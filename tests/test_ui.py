import tkinter as tk
import unittest
from unittest.mock import Mock

from src.citymove.domain import Bus, Network, Route, Stop, Tram, Trip
from tests.factories import make_walking_transfer_network
from src.citymove.ui import JOURNEY_COLOR, MainWindow, NetworkCanvas, compute_trip_position, SimulationClock, Paused, Playing, positions_at


class TestNetworkCanvas(unittest.TestCase):
    """Тести для інтерактивного полотна NetworkCanvas та графічного вікна MainWindow."""

    def setUp(self) -> None:
        """Створює приховане кореневе вікно Tkinter перед кожним тестом."""
        try:
            self.root = tk.Tk()
            self.root.withdraw()
        except tk.TclError:
            self.skipTest("Tkinter недоступний у даному середовищі")

        self.net = Network()
        self.net.stops = {
            "s1": Stop("s1", "Центральна", 50.4500, 30.5000),
            "s2": Stop("s2", "Вокзальна", 50.4600, 30.5200),
            "s3": Stop("s3", "Університет", 50.4700, 30.5400),
        }
        self.net.routes = {
            "r1": Route("r1", "10", Bus(), ["s1", "s2", "s3"]),
            "r2": Route("r2", "3", Tram(), ["s2", "s3"]),
        }

    def tearDown(self) -> None:
        """Знищує вікно Tkinter після завершення тесту."""
        if hasattr(self, "root") and self.root:
            self.root.destroy()

    def test_canvas_draw_network_stops_and_routes(self) -> None:
        """Перевірка успішного відмальовування зупинок, ліній маршрутів та підписів."""
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)

        stops = canvas.find_withtag("stop")
        routes = canvas.find_withtag("route")
        labels = canvas.find_withtag("stop_label")

        self.assertEqual(len(stops), 3)
        self.assertEqual(len(routes), 2)
        self.assertEqual(len(labels), 3)

    def test_canvas_init_empty_network(self) -> None:
        """Межовий випадок: ініціалізація полотна з порожньою мережею."""
        empty_net = Network()
        canvas = NetworkCanvas(self.root, network=empty_net, width=500, height=400)

        stops = canvas.find_withtag("stop")
        routes = canvas.find_withtag("route")
        empty_msgs = canvas.find_withtag("empty_msg")

        self.assertEqual(len(stops), 0)
        self.assertEqual(len(routes), 0)
        self.assertEqual(len(empty_msgs), 1)

    def test_canvas_single_stop_network(self) -> None:
        """Межовий випадок: мережа, що містить лише одну зупинку."""
        single_net = Network()
        single_net.stops["s1"] = Stop("s1", "Єдина", 50.0, 30.0)
        canvas = NetworkCanvas(self.root, network=single_net, width=400, height=300)

        stops = canvas.find_withtag("stop")
        self.assertEqual(len(stops), 1)
        x, y = canvas.geo_to_canvas(30.0, 50.0)
        self.assertAlmostEqual(x, 200.0, delta=50.0)
        self.assertAlmostEqual(y, 150.0, delta=50.0)

    def test_zoom_scaling_and_invalid_factor(self) -> None:
        """Тест масштабування полотна та реакції на некоректний коефіцієнт (помилкові дані)."""
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        initial_scale = canvas.scale

        # Збільшення масштабу
        canvas.zoom_in()
        self.assertGreater(canvas.scale, initial_scale)

        # Зменшення масштабу
        canvas.zoom_out()
        self.assertAlmostEqual(canvas.scale, initial_scale, places=5)

        # Помилкові дані: недодатний коефіцієнт масштабування
        with self.assertRaises(ValueError):
            canvas.zoom(0.0)

        with self.assertRaises(ValueError):
            canvas.zoom(-1.5)

    def test_pan_offsets(self) -> None:
        """Тест панорамування: зсув координат при перетягуванні полотна."""
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        x0, y0 = canvas.geo_to_canvas(30.5000, 50.4500)

        canvas.pan(25.0, -15.0)
        self.assertEqual(canvas.offset_x, 25.0)
        self.assertEqual(canvas.offset_y, -15.0)

        x1, y1 = canvas.geo_to_canvas(30.5000, 50.4500)
        self.assertAlmostEqual(x1, x0 + 25.0)
        self.assertAlmostEqual(y1, y0 - 15.0)

    def test_toggle_labels(self) -> None:
        """Тест показу та приховування підписів зупинок."""
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        self.assertTrue(canvas.show_labels)

        # Приховуємо підписи
        state = canvas.toggle_labels(False)
        self.assertFalse(state)
        self.assertFalse(canvas.show_labels)
        for label_id in canvas.find_withtag("stop_label"):
            self.assertEqual(canvas.itemcget(label_id, "state"), tk.HIDDEN)

        # Показуємо назад
        state = canvas.toggle_labels(True)
        self.assertTrue(state)
        self.assertTrue(canvas.show_labels)
        for label_id in canvas.find_withtag("stop_label"):
            self.assertEqual(canvas.itemcget(label_id, "state"), tk.NORMAL)

    def test_coordinate_roundtrip(self) -> None:
        """Тест двостороннього перетворення: geo -> canvas -> geo."""
        canvas = NetworkCanvas(self.root, network=self.net, width=800, height=600)
        orig_lon, orig_lat = 30.5123, 50.4567

        x, y = canvas.geo_to_canvas(orig_lon, orig_lat)
        recovered_lon, recovered_lat = canvas.canvas_to_geo(x, y)

        self.assertAlmostEqual(recovered_lon, orig_lon, places=5)
        self.assertAlmostEqual(recovered_lat, orig_lat, places=5)

    def test_transport_filter(self) -> None:
        """Тест фільтрації маршрутів за видами транспорту."""
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        self.assertEqual(len(canvas.find_withtag("route")), 2)

        # Залишаємо лише трамваї
        canvas.set_transport_filter({"Трамвай"})
        self.assertEqual(len(canvas.find_withtag("route")), 1)

        # Вимикаємо всі
        canvas.set_transport_filter(set())
        self.assertEqual(len(canvas.find_withtag("route")), 0)

    def test_stop_selection(self) -> None:
        """Тест вибору зупинки та оновлення стану полотна."""
        canvas = NetworkCanvas(self.root, network=self.net, width=600, height=400)
        canvas.selected_stop_id = "s1"
        canvas.draw_network()
        self.assertEqual(canvas.selected_stop_id, "s1")

    def test_main_window_creation(self) -> None:
        """Тест коректного створення головного вікна MainWindow з елементами керування."""
        app = MainWindow(network=self.net)
        app.withdraw()
        try:
            self.assertIsNotNone(app.canvas)
            self.assertEqual(len(app.canvas.find_withtag("stop")), 3)
            self.assertIn("Зупинок: 3", app.status.cget("text"))
        finally:
            app.destroy()

    def _build_routable_network(self) -> Network:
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

    def test_pair_selection_highlights_shortest_path(self) -> None:
        """Вибір пари зупинок запускає Дейкстру та підсвічує найкоротший шлях на полотні."""
        net = self._build_routable_network()
        canvas = NetworkCanvas(self.root, network=net, width=600, height=400)

        self.assertIsNone(canvas.select_stop("s1"))
        self.assertEqual(canvas.origin_stop_id, "s1")
        self.assertIsNone(canvas.destination_stop_id)

        journey = canvas.select_stop("s3")
        self.assertIsNotNone(journey)
        self.assertEqual(canvas.destination_stop_id, "s3")
        self.assertEqual(journey.arrival, 505.0)
        self.assertEqual(journey.transfers, 1)

        leg_items = canvas.find_withtag("journey_leg")
        self.assertEqual(len(leg_items), 2)
        self.assertEqual(canvas.itemcget(leg_items[0], "fill"), JOURNEY_COLOR)

    def test_third_click_resets_and_clear_route(self) -> None:
        """Третій клік починає новий вибір, а clear_route скидає шлях."""
        net = self._build_routable_network()
        canvas = NetworkCanvas(self.root, network=net, width=600, height=400)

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

    def test_unreachable_pair_sets_route_error(self) -> None:
        """Межовий випадок: недосяжна зупинка виставляє route_error без падіння GUI."""
        net = self._build_routable_network()
        app = MainWindow(network=net)
        app.withdraw()
        try:
            app.canvas.select_stop("s1")
            journey = app.canvas.select_stop("s4")
            self.assertIsNone(journey)
            self.assertIsNotNone(app.canvas.route_error)
            self.assertEqual(len(app.canvas.find_withtag("journey_leg")), 0)
            panel_text = app.info_text.get("1.0", tk.END)
            self.assertIn("s1", app.canvas.origin_stop_id)
            self.assertIn("Маршрут не знайдено", app.status.cget("text"))
            self.assertIn("❌", panel_text)
        finally:
            app.destroy()

    def test_main_window_displays_journey_details(self) -> None:
        """Бічна панель MainWindow виводить час, пересадки та ділянки знайденого шляху."""
        net = self._build_routable_network()
        app = MainWindow(network=net)
        app.withdraw()
        try:
            app.canvas.select_stop("s1")
            app.canvas.select_stop("s3")
            panel_text = app.info_text.get("1.0", tk.END)
            self.assertIn("Ділянки поїздки", panel_text)
            self.assertIn("08:25", panel_text)
            self.assertIn("Пересадок: 1", panel_text)
            self.assertIn("№10", panel_text)
            self.assertIn("№3", panel_text)
        finally:
            app.destroy()

    def test_walking_leg_is_drawn_as_dashes_and_shown_in_details(self) -> None:
        app = MainWindow(network=make_walking_transfer_network(), max_walk_m=200)
        app.withdraw()
        try:
            app.canvas.select_stop("A")
            journey = app.canvas.select_stop("D")
            self.assertEqual(journey.transfers, 1)
            item, = app.canvas.find_withtag("journey_leg_1")
            self.assertTrue(app.canvas.itemcget(item, "dash"))
            self.assertIn("Пішки", app.info_text.get("1.0", tk.END))
        finally:
            app.destroy()

    def test_compute_trip_position_interpolation_and_bounds(self) -> None:
        """Інтерполяція позиції рейсу на півдорозі та None поза межами розкладу."""
        net = self._build_routable_network()
        trip = net.trips["t1"]  # s1 (50.45, 30.50) о 480 -> s2 (50.46, 30.52) о 490
        pos = compute_trip_position(trip, 485.0, net.stops)
        self.assertIsNotNone(pos)
        self.assertAlmostEqual(pos[0], 30.51, places=4)
        self.assertAlmostEqual(pos[1], 50.455, places=4)
        self.assertIsNone(compute_trip_position(trip, 479.0, net.stops))
        self.assertIsNone(compute_trip_position(trip, 491.0, net.stops))

    def test_draw_vehicles_respects_sim_time_and_filter(self) -> None:
        """На полотні малюються лише активні у sim_time та дозволені фільтром рейси."""
        net = self._build_routable_network()
        canvas = NetworkCanvas(self.root, network=net, width=600, height=400)

        canvas.set_sim_time(485.0)  # активний лише t1 (Автобус)
        self.assertEqual(len(canvas.find_withtag("vehicle")), 1)
        self.assertEqual(len(canvas.find_withtag("vehicle_t1")), 1)

        canvas.set_transport_filter({"Трамвай"})
        self.assertEqual(len(canvas.find_withtag("vehicle")), 0)

        canvas.set_sim_time(470.0)  # до початку руху
        self.assertEqual(len(canvas.find_withtag("vehicle")), 0)

    def test_animation_start_pause_step_and_speed_error(self) -> None:
        """Керування анімацією (Пуск/Пауза, крок за швидкістю) та валідація speed <= 0."""
        net = self._build_routable_network()
        canvas = NetworkCanvas(self.root, network=net, width=600, height=400)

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

    def test_main_window_animation_controls(self) -> None:
        """Кнопка 'Пуск/Пауза' та повзунок швидкості в MainWindow керують анімацією."""
        net = self._build_routable_network()
        app = MainWindow(network=net)
        app.withdraw()
        try:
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
        finally:
            app.destroy()

class TestSimulationClock(unittest.TestCase):
    """Тести годинника симуляції та його станів."""

    def setUp(self) -> None:
        """
        Створює годинник симуляції перед кожним тестом.

        Mock замінює справжнє вікно Tkinter,
        дозволяючи тестувати логіку без запуску GUI.
        """
        self.root = Mock()
        self.clock = SimulationClock(
            self.root,
            start=480,
            speed=5.0
        )

    def test_paused_tick(self) -> None:
        """Перевіряє, що під час паузи час не змінюється."""
        self.clock.state.tick(self.clock, 1.0)

        self.assertEqual(self.clock.time, 480)

    def test_playing_tick(self) -> None:
        """Перевіряє збільшення часу в активному стані."""
        self.clock.toggle()
        self.clock.state.tick(self.clock, 2.0)

        self.assertEqual(self.clock.time, 490)

    def test_toggle_state(self) -> None:
        """Перевіряє перемикання між Paused та Playing."""
        self.assertIsInstance(self.clock.state, Paused)

        self.clock.toggle()
        self.assertIsInstance(self.clock.state, Playing)

        self.clock.toggle()
        self.assertIsInstance(self.clock.state, Paused)

    def test_state_notification(self) -> None:
        """Перевіряє сповіщення підписника про зміну стану."""
        callback = Mock()

        self.clock.subscribe("state", callback)
        self.clock.toggle()

        callback.assert_called_once_with(self.clock.state)

    def test_tick_notification(self) -> None:
        """Перевіряє сповіщення підписника про оновлення часу."""
        callback = Mock()

        self.clock.subscribe("tick", callback)
        self.clock.set_time(500)

        callback.assert_called_once_with(500)

    def test_midnight_transition(self) -> None:
        """Перевіряє зміну дня тижня після опівночі."""
        self.clock.set_time(1470)

        self.assertEqual(self.clock.time, 30)
        self.assertEqual(self.clock.weekday, 1)

class TestPositionsAt(unittest.TestCase):
    """Тести визначення координат активних рейсів без GUI."""

    def setUp(self) -> None:
        """Створює тестову мережу з двома зупинками та одним рейсом."""
        self.net = Network()

        self.net.add_node(Stop("s1", "Старт", 50.45, 30.50))
        self.net.add_node(Stop("s2", "Фініш", 50.46, 30.52))

        route = Route("r1", "10", Bus(), ["s1", "s2"])
        self.net.add_route(route)

        self.net.add_trip(
            Trip(
                "t1", route, 480, "w",
                [("s1", 480, 480), ("s2", 490, 490)]
            )
        )

    def test_midpoint(self) -> None:
        """Перевіряє координати транспорту на середині перегону."""
        positions = list(positions_at(self.net, 485, 0))

        self.assertEqual(len(positions), 1)

        trip, position = positions[0]

        self.assertEqual(trip.trip_id, "t1")
        self.assertAlmostEqual(position[0], 30.51)
        self.assertAlmostEqual(position[1], 50.455)

    def test_before_departure(self) -> None:
        """Перевіряє відсутність активних рейсів до відправлення."""
        positions = list(positions_at(self.net, 479, 0))

        self.assertEqual(positions, [])

        
if __name__ == "__main__":
    unittest.main()

