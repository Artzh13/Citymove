import io
import unittest
from unittest.mock import patch
import matplotlib
matplotlib.use("Agg")  # без вікон, щоб тести працювали в консолі

from src.citymove.domain import Stop, StopNotFoundError, Trip, Route, Bus, Metro, Network, Schedule
from src.citymove.analytics import (
    stop_info_table,
    print_stop_info,
    departure_board_table,
    print_departures_board,
    print_depatrures_board,
    route_intervals_table,
    route_summary_table,
    print_route_summary,
    print_route_intervals,
    route_headways,
    busiest_stops,
    plot_headway_histogram,
    plot_busiest_stops,
    new_axes,
    add_legend,
    console_report_table,
    generate_console_report,
    PRIMARY_COLOR,
    SERIES_COLORS,
    NetworkFrames,
    add_hour,
    trips_by_route_hour,
    trips_by_weekday_hour,
    headways,
    compare_service_scenarios,
    plot_scenario_hourly_comparison,

    BaseChart,
    TimeSpaceChart,
    TravelTimeHeatmapChart,
    plot_time_space_diagram,
    plot_travel_time_heatmap,
    travel_times_from_center,
    compare_service_scenarios,
    plot_scenario_hourly_comparison,
    CHARTS,
    HeadwayHistogramChart,
    BusiestStopsChart,
    AccessibilityReport,
    DayScenario,
    ExtraRouteScenario,
    compare_scenarios,
)
from matplotlib.figure import Figure
from run_tests import NOTEBOOK, nbconvert_available, run_notebook
from tests.factories import make_walking_transfer_network


class TestAnalytics(unittest.TestCase):

    def test_empty_routes(self):
        """Тест перевірки виведення інформації про зупинку без маршрутів"""
        sample_stop = Stop(
            stop_id="111_S_111",
            name="Університет",
            lat=45.909,
            lon=44.333,
        )
        sample_routes_list = []
        board_text = stop_info_table(sample_stop, sample_routes_list)
        self.assertIn("Маршрутів немає", board_text)

    def test_stop_info_success(self):
        """Тест успішного створення таблиці інформації про зупинку"""
        sample_stop = Stop(
            stop_id="111_S_111",
            name="Університет",
            lat=45.909,
            lon=44.333,
        )
        sample_routes_list = ["3A", "48", "53"]
        board_text = stop_info_table(sample_stop, sample_routes_list)

        self.assertIn("Назва:", board_text)
        self.assertIn("ID:", board_text)
        self.assertIn("Координати:", board_text)
        self.assertIn("Маршрути:", board_text)

    def test_departure_board_success(self):
        """Тест успішного створення табло відправлень для існуючої зупинки"""
        bus_unit = Bus()
        sample_route = Route(
            route_id="r_3a_1",
            short_name="3А",
            transport=bus_unit,
            stops=["S10", "S20", "пл. Ринок"],
        )
        sample_trips = [
            Trip(trip_id="T1", route=sample_route, start_time=495, service_id="weekday", stop_times=[])
        ]

        board_text = departure_board_table("S10", sample_trips)
        self.assertIn("ТАБЛО ВІДПРАВЛЕНЬ", board_text)
        self.assertIn("3А", board_text)
        self.assertIn("08:15:00", board_text)

    def test_departure_board_stop_not_found_exception(self):
        """Тест викидання винятку StopNotFoundError із збереженням stop_id"""
        bus_unit = Bus()
        sample_route = Route(
            route_id="r_3a_1",
            short_name="3А",
            transport=bus_unit,
            stops=["S10", "S20"],
        )
        sample_trips = [
            Trip(trip_id="T1", route=sample_route, start_time=495, service_id="weekday", stop_times=[])
        ]

        with self.assertRaises(StopNotFoundError) as ctx:
            departure_board_table("Неіснуюча Зупинка", sample_trips)
        self.assertEqual(ctx.exception.stop_id, "Неіснуюча Зупинка")

    def test_metro_unit_props(self):
        """Тест характеристик класу Metro та спадкування від TransportUnit"""
        metro = Metro()
        self.assertEqual(metro.speed, 40.0)
        self.assertEqual(metro.capacity, 1000)
        self.assertEqual(metro.fare, 20.0)
        self.assertEqual(metro.name(), "Метро")

    def test_route_intervals_table_success(self):
        """Тест генерації таблиці інтервалів руху для маршруту"""
        bus_unit = Bus()
        sample_route = Route(route_id="r1", short_name="1", transport=bus_unit, stops=["S1"])
        trips = [
            Trip(trip_id="T1", route=sample_route, start_time=600, service_id="w", stop_times=[]),
            Trip(trip_id="T2", route=sample_route, start_time=615, service_id="w", stop_times=[]),
            Trip(trip_id="T3", route=sample_route, start_time=645, service_id="w", stop_times=[]),
        ]
        table = route_intervals_table("r1", trips)
        self.assertIn("ІНТЕРВАЛИ РУХУ", table)
        self.assertIn("15", table)  # Мін
        self.assertIn("30", table)  # Макс

    def test_route_intervals_table_insufficient_trips(self):
        """Межовий випадок: менше ніж 2 рейси для розрахунку інтервалів"""
        bus_unit = Bus()
        sample_route = Route(route_id="r1", short_name="1", transport=bus_unit, stops=["S1"])
        trips_single = [
            Trip(trip_id="T1", route=sample_route, start_time=600, service_id="w", stop_times=[])
        ]
        table_single = route_intervals_table("r1", trips_single)
        self.assertIn("Недостатньо рейсів", table_single)

        table_empty = route_intervals_table("r1", [])
        self.assertIn("Недостатньо рейсів", table_empty)

    def test_console_report_table_and_generate(self):
        """Тест створення підсумкового консольного звіту для демонстрації 1"""
        net = Network()
        net.stops = {
            "s1": Stop("s1", "Центр", 50.45, 30.52),
            "s2": Stop("s2", "Вокзал", 50.44, 30.48),
        }
        route = Route("r1", "1", Bus(), ["s1", "s2"])
        net.routes = {"r1": route}
        net.trips = {"t1": Trip("t1", route, 480, "w", [("s1", 480, 480), ("s2", 500, 500)])}

        report = console_report_table(net)
        self.assertIn("ПІДСУМКОВИЙ ЗВІТ", report)
        self.assertIn("Кількість зупинок:  2", report)
        self.assertIn("Кількість маршрутів: 1", report)
        self.assertIn("Кількість рейсів:   1", report)
        self.assertIn("Автобус", report)

        # Перевірка виклику generate_console_report та виведення в stdout
        with patch("sys.stdout", new=io.StringIO()) as fake_out:
            ret = generate_console_report(net)
            self.assertEqual(ret, report)
            self.assertIn("ПІДСУМКОВИЙ ЗВІТ", fake_out.getvalue())

    def test_console_report_empty_network(self):
        """Межовий випадок: звіт по порожній мережі"""
        net = Network()
        report = console_report_table(net)
        self.assertIn("Кількість зупинок:  0", report)
        self.assertIn("(Немає даних)", report)

    def test_print_helpers(self):
        """Тест допоміжних функцій виведення в консоль та аліаса print_depatrures_board"""
        sample_stop = Stop("s1", "Тест", 50.0, 30.0)
        route = Route("r1", "10", Bus(), ["s1"])
        trip = Trip("t1", route, 600, "w", [("s1", 600, 600)])

        with patch("sys.stdout", new=io.StringIO()) as fake_out:
            print_stop_info(sample_stop, ["10"])
            print_departures_board("s1", [trip])
            print_depatrures_board("s1", [trip])  # перевірка аліаса
            print_route_intervals("r1", [trip])
            output = fake_out.getvalue()

        self.assertIn("ІНФОРМАЦІЯ ПРО ЗУПИНКУ", output)
        self.assertIn("ТАБЛО ВІДПРАВЛЕНЬ", output)
        self.assertIn("ІНТЕРВАЛИ РУХУ", output)



    def test_route_summary_table_and_print(self):
        """Тест генерації аналітичної картки маршруту та виведення в консоль"""
        bus = Bus()
        route = Route("r_10", "10", bus, ["s1", "s2", "s3"])
        trips = [
            Trip("t1", route, 480, "w", [("s1", 480, 480), ("s2", 490, 490), ("s3", 500, 500)]),
            Trip("t2", route, 510, "w", [("s1", 510, 510), ("s2", 520, 520), ("s3", 530, 530)]),
        ]
        card = route_summary_table(route, trips)
        self.assertIn("КАРТКА МАРШРУТУ 10", card)
        self.assertIn("Кількість зупинок:        3", card)
        self.assertIn("Кількість рейсів:         2", card)
        self.assertIn("08:00", card)
        self.assertIn("08:30", card)
        self.assertIn("30.0 хв", card)

        # Тест маршруту без рейсів
        empty_card = route_summary_table(route, [])
        self.assertIn("(немає даних про рейси)", empty_card)

        # Тест виклику print_route_summary
        with patch("sys.stdout", new=io.StringIO()) as fake_out:
            print_route_summary(route, trips)
            self.assertIn("КАРТКА МАРШРУТУ 10", fake_out.getvalue())


class TestCharts(unittest.TestCase):

    def test_route_headways(self):
        """Інтервали лише для вибраних service_id, нічна перерва (> max_gap) відкидається"""
        route = Route(route_id="r1", short_name="3А", transport=Bus(), stops=["S1"])
        trips = [
            Trip(f"T{start}{service}", route, start, service, [("S1", start, start)])
            for start, service in [(480, "wd"), (490, "wd"), (505, "wd"), (480, "we"), (900, "wd")]
        ]
        self.assertEqual(sorted(route_headways(trips, service_ids={"wd"})), [10, 15])

    def test_route_headways_all_services(self):
        """Інтервали для всіх рейсів, коли service_ids=None"""
        route = Route(route_id="r1", short_name="3А", transport=Bus(), stops=["S1"])
        trips = [
            Trip(f"T{start}", route, start, "w", [("S1", start, start)])
            for start in [480, 490, 505]
        ]
        self.assertEqual(route_headways(trips, service_ids=None), [10, 15])

    def test_busiest_stops(self):
        """Платформи з однаковою назвою сумуються, результат відсортований за спаданням"""
        network = Network()
        network.stops = {
            "A1": Stop("A1", "Вокзал", 50.4, 30.5),
            "A2": Stop("A2", "Вокзал", 50.4, 30.5),
            "B": Stop("B", "Парк", 50.5, 30.6),
        }
        network.edges = {
            "A1": [("B", 480, 5, "T1")],
            "A2": [("B", 490, 5, "T2")],
            "B": [("A1", 500, 5, "T3")] * 3,
        }
        self.assertEqual(busiest_stops(network), [("Парк", 3), ("Вокзал", 2)])

    def test_busiest_stops_top_limit(self):
        """Параметр top обмежує кількість повернутих зупинок"""
        network = Network()
        network.stops = {
            "s1": Stop("s1", "З1", 50.0, 30.0),
            "s2": Stop("s2", "З2", 50.1, 30.1),
            "s3": Stop("s3", "З3", 50.2, 30.2),
        }
        network.edges = {
            "s1": [("s2", 1, 1, "t1")],
            "s2": [("s3", 1, 1, "t1")],
            "s3": [],
        }
        self.assertEqual(len(busiest_stops(network, top=1)), 1)

    def test_busiest_stops_ignores_quotes(self):
        """Одна зупинка, записана з лапками й без, рахується як одна"""
        network = Network()
        network.stops = {
            "L1": Stop("L1", 'ст.м. "Лісова"', 50.4, 30.6),
            "L2": Stop("L2", "ст.м. Лісова", 50.4, 30.6),
        }
        network.edges = {
            "L1": [("L2", 480, 1, "T1")] * 2,
            "L2": [("L1", 490, 1, "T2")],
        }
        self.assertEqual(busiest_stops(network), [("ст.м. Лісова", 3)])

    def test_add_legend_style(self):
        """Шаблон для команди: серії беруть кольори SERIES_COLORS по порядку, легенда без рамки"""
        fig, ax = new_axes("Тест", "x", "y")
        first, = ax.plot([1, 2], [1, 2], label="a")
        second, = ax.plot([1, 2], [2, 1], label="b")
        self.assertEqual([first.get_color(), second.get_color()], SERIES_COLORS[:2])
        self.assertFalse(add_legend(ax).get_frame_on())

    def test_charts_common_style(self):
        """Обидва графіки в єдиному стилі: колір стовпців PRIMARY_COLOR і заголовок зліва"""
        for fig in [plot_headway_histogram([10, 15, 20]), plot_busiest_stops([("Парк", 3)])]:
            ax = fig.axes[0]
            self.assertEqual(matplotlib.colors.to_hex(ax.patches[0].get_facecolor()), PRIMARY_COLOR)
            self.assertTrue(ax.get_title(loc="left"))

    def test_charts_empty_data(self):
        """Межові дані: порожні дані для графіків викликають ValueError"""
        with self.assertRaises(ValueError):
            plot_headway_histogram([])
        with self.assertRaises(ValueError):
            plot_busiest_stops([])




class TestSprint2AnalyticsPipeline(unittest.TestCase):
    """Тести аналітичного конвеєра на базі Pandas (Спринт 2, Тиждень 5)."""

    def setUp(self):
        """Створення тестової мережі із заданими рейсами та розкладом."""
        self.net = Network()
        self.s1 = Stop("s1", "Центральна", 50.45, 30.52)
        self.s2 = Stop("s2", "Політехнічна", 50.45, 30.46)
        self.s3 = Stop("s3", "Шулявська", 50.45, 30.43)
        self.net.add_node(self.s1)
        self.net.add_node(self.s2)
        self.net.add_node(self.s3)

        self.r1 = Route("r1", "1", Bus(), ["s1", "s2", "s3"])
        self.net.add_route(self.r1)

        # Рейс 1: 08:00 (480 хв)
        self.t1 = Trip("t1", self.r1, 480, "weekday", [
            ("s1", 480, 480), ("s2", 490, 492), ("s3", 505, 505)
        ])
        # Рейс 2: 08:20 (500 хв)
        self.t2 = Trip("t2", self.r1, 500, "weekday", [
            ("s1", 500, 500), ("s2", 510, 512), ("s3", 525, 525)
        ])
        # Рейс 3: 09:00 (540 хв)
        self.t3 = Trip("t3", self.r1, 540, "weekend", [
            ("s1", 540, 540), ("s2", 550, 552), ("s3", 565, 565)
        ])

        self.net.add_trip(self.t1)
        self.net.add_trip(self.t2)
        self.net.add_trip(self.t3)

        # Додаємо підтримку calendar: будні (0..4), вихідні (5, 6)
        self.net.calendar = {
            "weekday": {0, 1, 2, 3, 4},
            "weekend": {5, 6}
        }

    def test_network_frames_adapter(self):
        """Адаптер NetworkFrames коректно створює 4 узгоджені DataFrame-и."""
        frames = NetworkFrames(self.net)
        self.assertEqual(len(frames.trips), 3)
        self.assertEqual(len(frames.stop_times), 9)
        self.assertEqual(len(frames.stops), 3)
        self.assertIn("trip_id", frames.trips.columns)
        self.assertIn("service_id", frames.trips.columns)
        self.assertIn("start_min", frames.trips.columns)
        self.assertIn("seq", frames.stop_times.columns)

    def test_add_hour_helper(self):
        """Функція add_hour коректно виділяє годину доби, враховуючи рейси після опівночі."""
        import pandas as pd
        df = pd.DataFrame({"start_min": [480, 500, 1470]})  # 08:00, 08:20, 24:30 (00:30)
        res = add_hour(df, "start_min")
        self.assertEqual(res["hour"].tolist(), [8, 8, 0])

    def test_trips_by_route_hour_aggregation(self):
        """Зведена таблиця 'маршрут x година': сума рейсів сходиться з повною кількістю."""
        frames = NetworkFrames(self.net)
        piv = trips_by_route_hour(frames)
        self.assertFalse(piv.empty)
        # Усього 3 рейси
        self.assertEqual(piv.values.sum(), 3)
        # О 8-й годині — 2 рейси, о 9-й годині — 1 рейс
        self.assertEqual(piv.loc[("Автобус", "1"), 8], 2)
        self.assertEqual(piv.loc[("Автобус", "1"), 9], 1)

    def test_trips_by_weekday_hour_aggregation(self):
        """Зведена таблиця 'день тижня x година': коректне розділення на будні й вихідні."""
        frames = NetworkFrames(self.net)
        piv = trips_by_weekday_hour(frames)
        self.assertFalse(piv.empty)
        # Понеділок (0) — 2 рейси о 8:00
        self.assertEqual(piv.loc[0, 8], 2)
        # Субота (5) — 1 рейс о 9:00
        self.assertEqual(piv.loc[5, 9], 1)

    def test_headways_pipeline(self):
        """Розрахунок інтервалів між рейсами через pandas groupby + diff."""
        frames = NetworkFrames(self.net)
        # Інтервал між t1 (480) та t2 (500) = 20 хв
        hw_all = headways(frames)
        self.assertEqual(hw_all, [20, 40])

        # Фільтр лише по буднях
        hw_weekdays = headways(frames, service_ids={"weekday"})
        self.assertEqual(hw_weekdays, [20])

    def test_empty_network_edge_case(self):
        """Межовий випадок: порожня мережа не викидає помилок і повертає порожні структури."""
        empty_net = Network()
        frames = NetworkFrames(empty_net)
        self.assertTrue(frames.trips.empty)
        self.assertTrue(frames.stop_times.empty)
        self.assertTrue(frames.stops.empty)
        self.assertTrue(trips_by_route_hour(frames).empty)
        self.assertTrue(trips_by_weekday_hour(frames).empty)
        self.assertEqual(headways(frames), [])

    def test_departure_board_with_exact_stop_times(self):
        """Табло відправлень показує фактичний час відправлення з проміжної зупинки."""
        # Зупинка s2: t1 відправляється о 492 хв (08:12), t2 о 512 хв (08:32)
        table = departure_board_table("s2", [self.t1, self.t2])
        self.assertIn("08:12:00", table)
        self.assertIn("08:32:00", table)
        self.assertIn("s3", table)  # кінцева зупинка

    def test_departure_board_terminal_stop_has_no_departures(self):
        """Межовий випадок: на кінцевій s3 рейси лише прибувають, тож відправлень немає."""
        table = departure_board_table("s3", [self.t1, self.t2])
        self.assertNotIn("08:25:00", table)
        self.assertNotIn("08:45:00", table)
        self.assertIn("Рейсів на сьогодні більше немає", table)


class TestSprint2ChartsWeek6(unittest.TestCase):
    def test_static_heatmap_uses_walking_links(self):
        frames = NetworkFrames(make_walking_transfer_network())
        chart = TravelTimeHeatmapChart(frames, "A", max_walk_m=200)
        times = chart._prepare_data().set_index("stop_id")["travel_min"]
        self.assertEqual(times["D"], 20)
        self.assertIn("без часу очікування", chart.title)

    """Тести графіків часово-просторової діаграми і теплокарти, ф також патерну Template Method."""

    def setUp(self):
        self.net = Network()
        self.s1 = Stop("s1", "Центр", 50.450, 30.520)
        self.s2 = Stop("s2", "Університет", 50.445, 30.505)
        self.s3 = Stop("s3", "Вокзал", 50.440, 30.490)
        self.s_iso = Stop("s_iso", "Околиця", 50.480, 30.600)
        for s in (self.s1, self.s2, self.s3, self.s_iso):
            self.net.add_node(s)

        self.r1 = Route("r1", "18", Bus(), ["s1", "s2", "s3"])
        self.net.add_route(self.r1)

        self.t1 = Trip("t1", self.r1, 480, "weekday", [
            ("s1", 480, 480), ("s2", 490, 491), ("s3", 505, 505)
        ])
        self.t2 = Trip("t2", self.r1, 500, "weekday", [
            ("s1", 500, 500), ("s2", 510, 511), ("s3", 525, 525)
        ])
        self.net.add_trip(self.t1)
        self.net.add_trip(self.t2)
        self.frames = NetworkFrames(self.net)

    def test_time_space_diagram_lines_and_style(self):
        """Графік 3 малює по одній лінії на кожен рейс у єдиному стилі CityMove."""
        fig = plot_time_space_diagram(self.frames, "r1")
        ax = fig.axes[0]
        self.assertEqual(len(ax.lines), 2)
        self.assertTrue(ax.get_title(loc="left"))

    def test_time_space_diagram_invalid_route_raises(self):
        """Межовий випадок: неіснуючий route_id викликає ValueError."""
        with self.assertRaises(ValueError):
            plot_time_space_diagram(self.frames, "unknown_route")

    def test_travel_times_from_center_values(self):
        """Перевірка часу доїзду: s1=0, s2=10, s3=25, s_iso=NaN."""
        df = travel_times_from_center(self.net, "s1", time_0=480.0).set_index("stop_id")
        self.assertEqual(df.loc["s1", "travel_min"], 0.0)
        self.assertEqual(df.loc["s2", "travel_min"], 10.0)
        self.assertEqual(df.loc["s3", "travel_min"], 25.0)
        self.assertTrue(df["travel_min"].isna().loc["s_iso"])

    def test_travel_time_heatmap_builds_and_has_colorbar(self):
        """Графік 4 будує фігуру з основними осями та шкалою colorbar."""
        fig = plot_travel_time_heatmap(self.frames, "s1", time_0=480.0)
        # 2 осі: основна карта + вісь colorbar
        self.assertEqual(len(fig.axes), 2)
        self.assertTrue(fig.axes[0].get_title(loc="left"))

    def test_travel_time_heatmap_unknown_stop_raises(self):
        """Межовий випадок: неіснуюча центральна зупинка викликає StopNotFoundError."""
        with self.assertRaises(StopNotFoundError):
            plot_travel_time_heatmap(self.frames, "nonexistent_stop")

class TestScenarioStrategies(unittest.TestCase):
    def test_departure_board_filters_by_calendar_and_time(self):
        network = make_walking_transfer_network()
        network.calendar.days["daily"] = {0}
        schedule = Schedule(network, network.calendar)
        self.assertIn("08:00:00", departure_board_table("A", schedule, start=475, end=485))
        self.assertNotIn("08:00:00", departure_board_table("A", schedule, weekday=6))

    def test_day_and_extra_route_comparison_preserve_original_network(self):
        network = make_walking_transfer_network()
        network.calendar.days.update({"daily": {0}})
        route = Route("extra", "2", Bus(), ["A", "D"])
        trip = Trip("extra-1", route, 480, "sunday", [("A", 480, 480), ("D", 490, 490)])
        self.assertEqual(compare_scenarios(
            network, [DayScenario("Неділя", 6), ExtraRouteScenario("Після", route, [trip])],
            {"Рейсів": lambda variant: len(variant.trips)},
        ).loc["Рейсів"].to_dict(), {"Неділя": 0, "Після": 3})
        self.assertNotIn("extra", network.routes)

    def test_accessibility_summary_and_isochrones_use_the_same_distances(self):
        report = AccessibilityReport(make_walking_transfer_network(), "A", max_walk_m=200)
        self.assertEqual(report.coverage_table().loc[15, "Від центру, %"], 75)
        self.assertEqual(report.coverage_table().loc[30, "Від центру, %"], 100)
        self.assertTrue(report.plot_isochrones().axes[0].get_legend())


class TestScenarioComparison(unittest.TestCase):
    """Тести порівняння буденного та вихідного сценаріїв (Спринт 2, звіт)."""

    def setUp(self) -> None:
        self.net = Network()
        self.net.add_node(Stop("s1", "Центр", 50.45, 30.52))
        self.net.add_node(Stop("s2", "Вокзал", 50.44, 30.49))
        r1 = Route("r1", "1", Bus(), ["s1", "s2"])
        self.net.add_route(r1)
        self.net.add_trip(Trip("t1", r1, 480, "wd", [("s1", 480, 480), ("s2", 495, 495)]))
        self.net.add_trip(Trip("t2", r1, 500, "wd", [("s1", 500, 500), ("s2", 515, 515)]))
        self.net.add_trip(Trip("t3", r1, 540, "we", [("s1", 540, 540), ("s2", 555, 555)]))
        self.frames = NetworkFrames(self.net)

    def test_compare_service_scenarios_metrics(self) -> None:
        """Перевіряє коректність підрахунку рейсів, інтервалів та пікової години."""
        df = compare_service_scenarios(self.frames, {"wd"}, {"we"}).set_index("Сценарій")
        self.assertEqual(df.loc["Буденний день", "Рейсів"], 2)
        self.assertEqual(df.loc["Буденний день", "Середній інтервал (хв)"], 20.0)
        self.assertEqual(df.loc["Буденний день", "Пікова година"], "08:00")
        self.assertEqual(df.loc["Вихідний день", "Рейсів"], 1)
        self.assertEqual(df.loc["Вихідний день", "Пікова година"], "09:00")

    def test_plot_scenario_hourly_comparison_lines(self) -> None:
        """Графік порівняння містить 2 серії у фірмових кольорах CityMove."""
        fig = plot_scenario_hourly_comparison(self.frames, {"wd"}, {"we"})
        ax = fig.axes[0]
        self.assertEqual(len(ax.lines), 2)
        self.assertEqual(ax.lines[0].get_color(), SERIES_COLORS[0])
        self.assertEqual(ax.lines[1].get_color(), SERIES_COLORS[1])

    def test_plot_scenario_hourly_comparison_empty_raises(self) -> None:
        """Помилкові дані: порожні вибірки сценаріїв викликають ValueError."""
        with self.assertRaises(ValueError):
            plot_scenario_hourly_comparison(self.frames, {"unknown"}, {"missing"})
        with self.assertRaises(ValueError):
            plot_scenario_hourly_comparison(NetworkFrames(Network()), {"wd"}, {"we"})


class TestChartsRegistryWeek8(unittest.TestCase):
    """Тиждень 8: реєстр CHARTS, єдиний інтерфейс графіків і автоматичний Run All ноутбука."""

    def setUp(self) -> None:
        self.net = Network()
        self.net.add_node(Stop("s1", "Центр", 50.45, 30.52))
        self.net.add_node(Stop("s2", "Вокзал", 50.44, 30.49))
        r1 = Route("r1", "1", Bus(), ["s1", "s2"])
        self.net.add_route(r1)
        for i, start in enumerate([480, 490, 505]):
            self.net.add_trip(Trip(f"t{i}", r1, start, "wd", [("s1", start, start), ("s2", start + 15, start + 15)]))
        self.frames = NetworkFrames(self.net)

    def test_registry_has_all_four_chart_types(self) -> None:
        """У CHARTS зареєстровано всі 4 типи графіків, і кожен — нащадок BaseChart."""
        self.assertEqual(set(CHARTS), {"headways", "busiest", "timespace", "heatmap"})
        for chart_cls in CHARTS.values():
            self.assertTrue(issubclass(chart_cls, BaseChart))

    def test_each_chart_class_returns_figure_with_units(self) -> None:
        """Кожен клас графіка повертає Figure, а на осі X підписано одиницю виміру (після коми)."""
        charts = [
            CHARTS["headways"]([10, 15, 10]),
            CHARTS["busiest"](busiest_stops(self.net, top=2)),
            CHARTS["timespace"](self.frames, "r1"),
            CHARTS["heatmap"](self.frames, "s1", time_0=480.0),
        ]
        for chart in charts:
            fig = chart.build()
            self.assertIsInstance(fig, Figure)
            self.assertIn(",", fig.axes[0].get_xlabel())

    def test_wrappers_keep_old_behaviour(self) -> None:
        """Старі функції стали обгортками над класами: той самий колір стовпців і порожні дані -> ValueError."""
        fig = plot_headway_histogram([10, 15])
        self.assertEqual(fig.axes[0].patches[0].get_facecolor()[:3], matplotlib.colors.to_rgb(PRIMARY_COLOR))
        with self.assertRaises(ValueError):
            BusiestStopsChart([]).build()
        with self.assertRaises(ValueError):
            HeadwayHistogramChart([]).build()

    def test_run_notebook_skips_without_nbconvert(self) -> None:
        """Межовий випадок: без nbconvert запуск ноутбука пропускається з повідомленням, а не падає."""
        with patch("run_tests.nbconvert_available", return_value=False), \
                patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertTrue(run_notebook())
        self.assertIn("пропускаю", out.getvalue())

    def test_report_notebook_runs_all_cells(self) -> None:
        """notebooks/report.ipynb виконується від початку до кінця (Run All) без помилок."""
        if not nbconvert_available():
            self.skipTest("nbconvert не встановлено")
        if not (NOTEBOOK.parent.parent / "data" / "gtfs_static").exists():
            self.skipTest("немає фіду data/gtfs_static")
        self.assertTrue(run_notebook())


if __name__ == "__main__":
    unittest.main()
