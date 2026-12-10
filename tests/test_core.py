import unittest
import numpy as np

from src.citymove.core import (
    generate_radial_ring_network,
    verify_synthetic_network,
    generate_transfer_benchmark_network,
    format_benchmark_report,
    build_graph,
    shortest_path_from,
    find_journey,
    INF,
    degree_centrality,
    network_diameter,
    average_shortest_path_length,
    calculate_network_metrics,
    build_adjacency_matrix,
    build_travel_time_matrix,
    floyd_warshall,
    floyd_warshall_matrix,
    all_pairs_dijkstra,
    compare_floyd_warshall_vs_dijkstra,
    TransportRouter,
    active_trips,
    walking_matrix,
    distance_matrix,
    reachability,
    coverage_from,
    coverage_all,
    isochrone_stops,
)
from src.citymove.domain import (
    Stop,
    Bus,
    Route,
    Trip,
    Network,
    StopNotFoundError,
    RouteNotFoundError,
    DisconnectedNetworkError,
    ServiceCalendar,
)

def make_network(trips: list[tuple[str, list[tuple[str, int, int]]]]) -> Network:
    """Створює синтетичну мережу із зупинками A, B, C, D та заданими рейсами."""
    net = Network()
    for i, stop_id in enumerate("ABCD"):
        net.add_node(Stop(stop_id, f"Зупинка {stop_id}", 50.0 + i / 100, 30.0 + i / 100))

    for trip_id, stop_times in trips:
        route = Route(f"r_{trip_id}", trip_id, Bus(), [s for s, _, _ in stop_times])
        net.routes[route.route_id] = route
        net.trips[trip_id] = Trip(trip_id, route, stop_times[0][2], "weekday", stop_times)
    return net


class TestCore(unittest.TestCase):

    def test_build_graph(self):
        """Ребра у форматі (dep, travel, trip_idx, next_idx), відсортовані за відправленням."""
        net = make_network([
            ("t1", [("A", 620, 620), ("B", 630, 630)]),
            ("t2", [("A", 600, 600), ("B", 605, 606), ("C", 615, 615)]),
        ])
        stop_to_idx, M, graph = build_graph(net)

        self.assertEqual(M, 2)
        self.assertEqual(len(graph), 4)

        a, b, c = stop_to_idx["A"], stop_to_idx["B"], stop_to_idx["C"]
        # Ребра з A відсортовані: спочатку t2 (600), потім t1 (620)
        self.assertEqual(graph[a], [(600.0, 5.0, 1, b), (620.0, 10.0, 0, b)])
        self.assertEqual(graph[b], [(606.0, 9.0, 1, c)])
        self.assertEqual(graph[c], [])

    def test_build_graph_skips_unknown_stops(self):
        """Ребра до зупинок, яких немає в мережі, пропускаються."""
        net = make_network([("t1", [("A", 600, 600), ("X", 610, 610)])])
        _, _, graph = build_graph(net)
        self.assertTrue(all(edges == [] for edges in graph))

    def test_direct_trip(self):
        """Прямий рейс без пересадок: час прибуття на кінцеву зупинку."""
        net = make_network([("t1", [("A", 600, 600), ("B", 610, 611), ("C", 620, 620)])])
        self.assertEqual(shortest_path_from(net, "A", "C", 590.0), 620.0)

    def test_same_trip_no_penalty(self):
        """Проїзд кількох зупинок одним рейсом не отримує штраф за пересадку."""
        net = make_network([("t1", [("A", 600, 600), ("B", 610, 611), ("C", 620, 620)])])
        self.assertEqual(shortest_path_from(net, "A", "C", 590.0, penalty=100), 620.0)

    def test_missed_departure_waits_next(self):
        """Якщо пасажир спізнився на рейс, береться наступний."""
        net = make_network([
            ("t1", [("A", 600, 600), ("B", 610, 610)]),
            ("t2", [("A", 630, 630), ("B", 640, 640)]),
        ])
        self.assertEqual(shortest_path_from(net, "A", "B", 605.0), 640.0)

    def test_transfer_penalty(self):
        """При пересадці між рейсами додається штраф."""
        net = make_network([
            ("t1", [("A", 600, 600), ("B", 610, 610)]),
            ("t2", [("B", 615, 615), ("C", 625, 625)]),
        ])
        self.assertEqual(shortest_path_from(net, "A", "C", 600.0), 625.0)
        self.assertEqual(shortest_path_from(net, "A", "C", 600.0, penalty=5), 630.0)

    def test_penalty_changes_best_route(self):
        """Зі штрафом вигідніше обрати повільніший прямий рейс замість пересадки."""
        net = make_network([
            ("t1", [("A", 600, 600), ("B", 610, 610)]),
            ("t2", [("B", 615, 615), ("C", 625, 625)]),
            ("t3", [("A", 600, 600), ("C", 628, 628)]),
        ])
        self.assertEqual(shortest_path_from(net, "A", "C", 600.0, penalty=0), 625.0)
        self.assertEqual(shortest_path_from(net, "A", "C", 600.0, penalty=5), 628.0)

    def test_stop_not_found(self):
        """Неіснуюча зупинка має кидати StopNotFoundError."""
        net = make_network([("t1", [("A", 600, 600), ("B", 610, 610)])])
        with self.assertRaises(StopNotFoundError):
            shortest_path_from(net, "A", "Z", 600.0)
        with self.assertRaises(StopNotFoundError):
            shortest_path_from(net, "Z", "A", 600.0)

    def test_route_not_found(self):
        """Немає шляху (недосяжна зупинка або всі рейси вже відійшли) — RouteNotFoundError."""
        net = make_network([("t1", [("A", 600, 600), ("B", 610, 610)])])
        with self.assertRaises(RouteNotFoundError):
            shortest_path_from(net, "A", "D", 590.0)
        with self.assertRaises(RouteNotFoundError):
            shortest_path_from(net, "A", "B", 700.0)

    def test_inf_constant(self):
        """INF значно більший за будь-який реальний час у хвилинах."""
        self.assertGreater(INF, 48 * 60)

    def test_penalty_does_not_block_same_trip(self):
        """Після пересадки зі штрафом можна їхати тим самим рейсом далі (регресія)."""
        net = make_network([
            ("t1", [("A", 600, 600), ("B", 610, 610)]),
            ("t2", [("B", 615, 615), ("C", 625, 625), ("D", 635, 635)]),
        ])
        journey = find_journey(net, "A", "D", 600.0, penalty=5)
        self.assertEqual(journey.arrival, 635.0)
        self.assertEqual(journey.cost, 640.0)

    def test_journey_legs_and_transfers(self):
        """Перегони одного рейсу об'єднуються в одну ділянку, пересадки рахуються."""
        net = make_network([
            ("t1", [("A", 600, 600), ("B", 610, 611), ("C", 620, 620)]),
            ("t2", [("C", 622, 622), ("D", 630, 630)]),
        ])
        journey = find_journey(net, "A", "D", 590.0, penalty=3)
        self.assertEqual(journey.transfers, 1)
        self.assertEqual(journey.legs, [
            ("t1", "A", "C", 600.0, 620.0),
            ("t2", "C", "D", 622.0, 630.0),
        ])
        self.assertEqual((journey.arrival, journey.cost), (630.0, 633.0))

    def test_large_penalty_prefers_fewer_transfers(self):
        """Великий штраф змушує обрати маршрут без пересадок, навіть якщо він довший."""
        net = make_network([
            ("t1", [("A", 600, 600), ("B", 605, 605)]),
            ("t2", [("B", 606, 606), ("D", 610, 610)]),
            ("t3", [("A", 600, 600), ("C", 630, 630), ("D", 660, 660)]),
        ])
        self.assertEqual(find_journey(net, "A", "D", 600.0, penalty=0).legs[0][0], "t1")
        journey = find_journey(net, "A", "D", 600.0, penalty=100)
        self.assertEqual(journey.transfers, 0)
        self.assertEqual(journey.legs, [("t3", "A", "D", 600.0, 660.0)])

    def test_same_start_and_end(self):
        """Межовий випадок: початкова й кінцева зупинки збігаються — поїздка не потрібна."""
        net = make_network([("t1", [("A", 600, 600), ("B", 610, 610)])])
        journey = find_journey(net, "A", "A", 590.0, penalty=5)
        self.assertEqual((journey.arrival, journey.cost, journey.transfers), (590.0, 590.0, 0))
        self.assertEqual(journey.legs, [])

    def test_degree_centrality_linear_network(self):
        """Ступенева центральність для лінійної мережі A-B-C-D."""
        net = make_network([("t1", [("A", 600, 600), ("B", 610, 610), ("C", 620, 620), ("D", 630, 630)])])
        centrality = degree_centrality(net, normalized=True)
        # N=4: крайні мають 1 сусіда (1/3), внутрішні - 2 сусідів (2/3)
        self.assertAlmostEqual(centrality["A"], 1 / 3)
        self.assertAlmostEqual(centrality["B"], 2 / 3)
        self.assertAlmostEqual(centrality["C"], 2 / 3)
        self.assertAlmostEqual(centrality["D"], 1 / 3)

        raw_centrality = degree_centrality(net, normalized=False)
        self.assertEqual(raw_centrality["A"], 1.0)
        self.assertEqual(raw_centrality["B"], 2.0)

    def test_degree_centrality_star_network(self):
        """Ступенева центральність для зіркової мережі з центральним хабом B."""
        net = Network()
        for s in "ABCD":
            net.add_node(Stop(s, f"Зупинка {s}", 50.0, 30.0))
        # B з'єднаний з A, C, D
        for target in ["A", "C", "D"]:
            r = Route(f"r_{target}", f"B-{target}", Bus(), ["B", target])
            net.routes[r.route_id] = r
            net.trips[f"t_{target}"] = Trip(f"t_{target}", r, 600, "w", [("B", 600, 600), (target, 610, 610)])

        centrality = degree_centrality(net, normalized=True)
        self.assertAlmostEqual(centrality["B"], 1.0)  # B з'єднаний з усіма іншими 3 вузлами: 3/3 = 1.0
        self.assertAlmostEqual(centrality["A"], 1 / 3)
        self.assertAlmostEqual(centrality["C"], 1 / 3)
        self.assertAlmostEqual(centrality["D"], 1 / 3)

    def test_network_diameter_linear(self):
        """Діаметр лінійної мережі A-B-C-D дорівнює 3 перегонам."""
        net = make_network([("t1", [("A", 600, 600), ("B", 610, 610), ("C", 620, 620), ("D", 630, 630)])])
        self.assertEqual(network_diameter(net), 3)

    def test_network_diameter_disconnected(self):
        """Діаметр незв'язної мережі за замовчуванням повертає inf, а з ignore_disconnected - макс. компонент."""
        net = Network()
        for s in "ABCD":
            net.add_node(Stop(s, f"Зупинка {s}", 50.0, 30.0))
        # Дві ізольовані пари: A-B та C-D
        r1 = Route("r1", "1", Bus(), ["A", "B"])
        r2 = Route("r2", "2", Bus(), ["C", "D"])
        net.routes["r1"] = r1
        net.routes["r2"] = r2
        net.trips["t1"] = Trip("t1", r1, 600, "w", [("A", 600, 600), ("B", 610, 610)])
        net.trips["t2"] = Trip("t2", r2, 600, "w", [("C", 600, 600), ("D", 610, 610)])

        self.assertEqual(network_diameter(net), float('inf'))
        self.assertEqual(network_diameter(net, ignore_disconnected=True), 1)

    def test_average_shortest_path_length_linear(self):
        """Середня довжина найкоротшого шляху для A-B-C-D дорівнює 5/3 (1.666...)."""
        net = make_network([("t1", [("A", 600, 600), ("B", 610, 610), ("C", 620, 620), ("D", 630, 630)])])
        # Пари: A-B(1), A-C(2), A-D(3), B-C(1), B-D(2), C-D(1) -> всього 10 для 6 пар -> 10/6 = 5/3
        self.assertAlmostEqual(average_shortest_path_length(net), 5 / 3)

    def test_average_shortest_path_length_disconnected_raises(self):
        """Для незв'язної мережі без прапорця ignore_disconnected викидається DisconnectedNetworkError."""
        net = Network()
        for s in ["A", "B", "C"]:
            net.add_node(Stop(s, f"Зупинка {s}", 50.0, 30.0))
        # З'єднані лише A і B, C ізольована
        r1 = Route("r1", "1", Bus(), ["A", "B"])
        net.routes["r1"] = r1
        net.trips["t1"] = Trip("t1", r1, 600, "w", [("A", 600, 600), ("B", 610, 610)])

        with self.assertRaises(DisconnectedNetworkError):
            average_shortest_path_length(net)

        # З ignore_disconnected рахується для досяжної пари A-B
        self.assertEqual(average_shortest_path_length(net, ignore_disconnected=True), 1.0)

    def test_metrics_empty_and_single_node(self):
        """Межові випадки: порожня мережа та мережа з однією зупинкою."""
        net_empty = Network()
        self.assertEqual(degree_centrality(net_empty), {})
        self.assertEqual(network_diameter(net_empty), 0)
        self.assertEqual(average_shortest_path_length(net_empty), 0.0)

        net_single = Network()
        net_single.add_node(Stop("A", "Зупинка A", 50.0, 30.0))
        self.assertEqual(degree_centrality(net_single), {"A": 0.0})
        self.assertEqual(network_diameter(net_single), 0)
        self.assertEqual(average_shortest_path_length(net_single), 0.0)

    def test_calculate_network_metrics_and_router_wrapper(self):
        """Перевірка комплексної функції calculate_network_metrics та методів TransportRouter."""
        net = Network()
        for i, stop_id in enumerate("ABC"):
            net.add_node(Stop(stop_id, f"Зупинка {stop_id}", 50.0 + i / 100, 30.0 + i / 100))
        r = Route("r1", "1", Bus(), ["A", "B", "C"])
        net.routes["r1"] = r
        net.trips["t1"] = Trip("t1", r, 600, "w", [("A", 600, 600), ("B", 610, 610), ("C", 620, 620)])

        metrics = calculate_network_metrics(net)

        self.assertIn("degree_centrality", metrics)
        self.assertIn("diameter", metrics)
        self.assertIn("average_path_length", metrics)
        self.assertEqual(metrics["diameter"], 2)
        self.assertAlmostEqual(metrics["average_path_length"], 4 / 3)

        # Тест виклику через TransportRouter
        router = TransportRouter(net)
        self.assertEqual(router.network_diameter(), 2)
        self.assertAlmostEqual(router.average_shortest_path_length(), 4 / 3)
        self.assertEqual(router.network_metrics()["diameter"], 2)

class TestSyntheticBenchmark(unittest.TestCase):
    def setUp(self):
        self.net = generate_radial_ring_network()

    def test_routing_known_values(self):
        self.assertEqual(shortest_path_from(self.net, "C", "R3", 600.0), 610.0)
        self.assertEqual(shortest_path_from(self.net, "C", "R3", 600.0, penalty=5.0), 610.0)

    def test_metrics_known_values(self):
        deg = degree_centrality(self.net, normalized=False)
        self.assertEqual(deg["C"], 4.0)
        self.assertEqual(deg["R1"], 3.0)
        self.assertEqual(network_diameter(self.net), 2)
        self.assertTrue(abs(average_shortest_path_length(self.net) - 1.2) < 1e-6)

    def test_verify_function(self):
        results = verify_synthetic_network()
        for ok in results.values():
            self.assertTrue(ok)




class TestWeek4TransferBenchmark(unittest.TestCase):
    def setUp(self):
        self.net = generate_transfer_benchmark_network()

    def test_transfer_penalty_switching_decision(self):
        """Без штрафу обирається експрес з пересадкою, зі штрафом 15 — прямий рейс."""
        j_cheap = find_journey(self.net, "A", "D", 600.0, penalty=0.0)
        self.assertEqual(j_cheap.arrival, 618.0)
        self.assertEqual(j_cheap.cost, 618.0)
        self.assertEqual(j_cheap.transfers, 1)
        self.assertEqual([leg[0] for leg in j_cheap.legs], ["t_exp1", "t_exp2"])

        j_penalized = find_journey(self.net, "A", "D", 600.0, penalty=15.0)
        self.assertEqual(j_penalized.arrival, 630.0)
        self.assertEqual(j_penalized.cost, 630.0)
        self.assertEqual(j_penalized.transfers, 0)
        self.assertEqual([leg[0] for leg in j_penalized.legs], ["t_direct"])

    def test_missed_connection_after_departure(self):
        """якщо пасажир шукає рейс після відправлення (615 хв), шлях не знаходиться"""
        with self.assertRaises(RouteNotFoundError):
            find_journey(self.net, "A", "D", 615.0)

    def test_unreachable_isolated_stop(self):
        """якщо зупинка ISO відсутня в рейсах то викидати RouteNotFoundError"""
        with self.assertRaises(RouteNotFoundError):
            find_journey(self.net, "A", "ISO", 600.0)

    def test_format_benchmark_report_content(self):
        """Перевірка формування консольного звіту для Демонстрації 1"""
        report = format_benchmark_report()
        self.assertIsInstance(report, str)
        self.assertIn("РЕЗУЛЬТАТИ ВЕРИФІКАЦІЇ", report)
        self.assertIn("[OK]", report)


class TestNumpyMatrices(unittest.TestCase):
    def setUp(self):
        """Використовуємо вже існуючу бенчмарк-мережу A->B->C->D."""
        self.net = generate_transfer_benchmark_network()

    def test_adjacency_shape(self):
        """Матриця має форму N×N."""
        idx, mat = build_adjacency_matrix(self.net)
        N = len(self.net.stops)
        self.assertEqual(mat.shape, (N, N))

    def test_adjacency_dtype(self):
        """Матриця має тип float64."""
        _, mat = build_adjacency_matrix(self.net)
        self.assertEqual(mat.dtype, np.float64)

    def test_adjacency_known_edges(self):
        """A->B, B->D мають бути 1; A->D — 0 (немає прямого перегону)."""
        idx, mat = build_adjacency_matrix(self.net)
        self.assertEqual(mat[idx["A"], idx["B"]], 1.0)
        self.assertEqual(mat[idx["B"], idx["D"]], 1.0)
        self.assertEqual(mat[idx["A"], idx["D"]], 0.0)

    def test_adjacency_no_self_loops(self):
        """Діагональ матриці суміжності = 0."""
        _, mat = build_adjacency_matrix(self.net)
        self.assertTrue(np.all(np.diag(mat) == 0.0))

    def test_travel_time_shape(self):
        """Матриця часів має форму N×N."""
        idx, mat = build_travel_time_matrix(self.net)
        N = len(self.net.stops)
        self.assertEqual(mat.shape, (N, N))

    def test_travel_time_diagonal_zero(self):
        """Діагональ матриці часів = 0."""
        _, mat = build_travel_time_matrix(self.net)
        self.assertTrue(np.all(np.diag(mat) == 0.0))

    def test_travel_time_known_values(self):
        """
        В бенчмарк-мережі:
        t_direct: A(600)->B(610)->C(620)->D(630) => A->B=10, B->C=10, C->D=10
        t_exp1:   A(600)->B(608)                 => A->B=8  (менше за 10, тут мінімум!)
        t_exp2:   B(610)->D(618)                 => B->D=8
        """
        idx, mat = build_travel_time_matrix(self.net)
        self.assertEqual(mat[idx["A"], idx["B"]], 8.0)   # мінімум з двох рейсів
        self.assertEqual(mat[idx["B"], idx["C"]], 10.0)
        self.assertEqual(mat[idx["B"], idx["D"]], 8.0)
        self.assertTrue(np.isinf(mat[idx["A"], idx["D"]]))  # немає прямого
        
    def test_travel_time_isolated_stop(self):
        """ISO — ізольована зупинка, всі її рядки/стовпці = inf (крім діагоналі)."""
        idx, mat = build_travel_time_matrix(self.net)
        iso = idx["ISO"]
        row = mat[iso, :]
        col = mat[:, iso]
        # Крім діагоналі — все inf
        self.assertTrue(np.isinf(row[np.arange(len(row)) != iso]).all())
        self.assertTrue(np.isinf(col[np.arange(len(col)) != iso]).all())

class TestFloydWarshallAndComparison(unittest.TestCase):
    """Тести для векторизованого Флойда–Воршелла та порівняння з Дейкстрою."""

    def test_floyd_warshall_known_shortest_paths(self) -> None:
        """Перевіряє транзитні найкоротші шляхи на мережі з пересадками."""
        net = generate_transfer_benchmark_network()
        idx, dist = floyd_warshall(net)

        # A->B (8) + B->D (8) = 16; A->B (8) + B->C (10) = 18
        self.assertEqual(dist[idx["A"], idx["D"]], 16.0)
        self.assertEqual(dist[idx["A"], idx["C"]], 18.0)
        self.assertEqual(dist[idx["A"], idx["A"]], 0.0)
        self.assertTrue(np.isinf(dist[idx["A"], idx["ISO"]]))

    def test_floyd_warshall_matches_all_pairs_dijkstra(self) -> None:
        """Матриці Флойда–Воршелла та багаторазової Дейкстри мають збігатися."""
        for net in (generate_transfer_benchmark_network(), generate_radial_ring_network()):
            _, fw_dist = floyd_warshall(net)
            _, dj_dist = all_pairs_dijkstra(net)
            self.assertTrue(np.array_equal(np.isinf(fw_dist), np.isinf(dj_dist)))
            finite = np.isfinite(fw_dist)
            self.assertTrue(np.allclose(fw_dist[finite], dj_dist[finite]))

    def test_compare_floyd_warshall_vs_dijkstra_metrics(self) -> None:
        """Перевіряє структуру та валідність звіту порівняння."""
        net = generate_radial_ring_network()
        stats = compare_floyd_warshall_vs_dijkstra(net)

        self.assertEqual(stats["stops_count"], 5)
        self.assertTrue(stats["matrices_match"])
        self.assertEqual(stats["max_diff"], 0.0)
        self.assertGreaterEqual(stats["fw_time_sec"], 0.0)
        self.assertGreaterEqual(stats["dijkstra_time_sec"], 0.0)

    def test_floyd_warshall_edge_and_invalid_inputs(self) -> None:
        """Межові та помилкові випадки: порожня мережа, 1 вузол, неквадратна і < 0."""
        _, empty_dist = floyd_warshall(Network())
        self.assertEqual(empty_dist.shape, (0, 0))

        single_net = Network()
        single_net.add_node(Stop("S1", "Одна", 50.0, 30.0))
        _, single_dist = floyd_warshall(single_net)
        self.assertEqual(single_dist.shape, (1, 1))
        self.assertEqual(single_dist[0, 0], 0.0)

        with self.assertRaises(ValueError):
            floyd_warshall_matrix(np.zeros((2, 3), dtype=np.float64))

        with self.assertRaises(ValueError):
            floyd_warshall_matrix(np.array([[0.0, -5.0], [np.inf, 0.0]]))


class TestIsochronesAndWeekday(unittest.TestCase):
    """Тиждень 7: ізохрони на статичній матриці і фільтр рейсів за днем тижня."""

    def setUp(self) -> None:
        # Лінія A -> B -> C: по 10 хв на перегін, D ізольована
        self.net = make_network([("t1", [("A", 600, 600), ("B", 610, 610), ("C", 620, 620)])])
        self.idx, self.dist = distance_matrix(self.net)

    def test_line_known_coverage(self) -> None:
        """З A за 10 хв досяжні A і B, за 20 хв — ще й C; D недосяжна ніколи."""
        a = self.idx["A"]
        self.assertEqual(coverage_from(self.dist, a, (10, 20)), {10: 0.5, 20: 0.75})
        self.assertEqual(isochrone_stops(self.idx, self.dist, "A", 20), ["A", "B", "C"])
        # Пари: 4 діагональні + A-B, B-C, A-C (20 хв) = 7 з 16
        self.assertEqual(coverage_all(self.dist, (20,)), {20: 7 / 16})

    def test_zero_limit_only_source(self) -> None:
        """Межовий: ліміт 0 — досяжна лише сама зупинка."""
        self.assertEqual(isochrone_stops(self.idx, self.dist, "B", 0), ["B"])
        self.assertEqual(coverage_from(self.dist, self.idx["B"], (0,)), {0: 0.25})

    def test_isochrone_invalid_inputs(self) -> None:
        """Помилкові дані: від'ємний ліміт, невідома зупинка, порожня матриця."""
        with self.assertRaises(ValueError):
            reachability(self.dist, -1)
        with self.assertRaises(StopNotFoundError):
            isochrone_stops(self.idx, self.dist, "Z", 15)
        with self.assertRaises(ValueError):
            coverage_all(np.zeros((0, 0)))

    def test_sunday_filter_removes_weekday_trips(self) -> None:
        """Фільтр неділі прибирає будні рейси з графа, матриці і пошуку."""
        net = make_network([("t1", [("A", 600, 600), ("B", 610, 610)])])
        net.calendar = ServiceCalendar({"weekday": {0, 1, 2, 3, 4}})

        self.assertEqual(len(active_trips(net, 0)), 1)
        self.assertEqual(active_trips(net, 6), [])
        _, mat = build_travel_time_matrix(net, weekday=6)
        self.assertTrue(np.isinf(mat[0, 1]))
        self.assertEqual(find_journey(net, "A", "B", 590.0, weekday=0).arrival, 610.0)
        with self.assertRaises(RouteNotFoundError):
            find_journey(net, "A", "B", 590.0, weekday=6)
        with self.assertRaises(RouteNotFoundError):
            TransportRouter(net, weekday=6).shortest_path_from("A", "B", 590.0)
        with self.assertRaises(ValueError):
            active_trips(net, 7)

    def test_walking_matrix_boundary(self) -> None:
        """Пішохідна матриця симетрична, з нулями на діагоналі й inf далі за max_m."""
        stops = [Stop("P", "P", 50.0, 30.0), Stop("Q", "Q", 50.001, 30.0), Stop("R", "R", 50.1, 30.0)]
        walk = walking_matrix(stops, 200, 4.5)
        self.assertTrue(np.array_equal(walk, walk.T))
        self.assertTrue(np.all(np.diag(walk) == 0))
        # P-Q ≈ 111 м ≈ 1,5 хв пішки, P-R ≈ 11 км — далі за межу
        self.assertAlmostEqual(walk[0, 1], 111.19 / 75, places=2)
        self.assertTrue(np.isinf(walk[0, 2]))
        with self.assertRaises(ValueError):
            walking_matrix(stops, 200, 0)

    def test_distance_matrix_with_walking_joins_parts(self) -> None:
        """Пішки C -> D (≈1,4 км) зшивають ізольовану D з лінією."""
        _, dist = distance_matrix(self.net, max_walk_m=2000, walk_kmh=6)
        a, d = self.idx["A"], self.idx["D"]
        self.assertTrue(np.isfinite(dist[a, d]))
        self.assertGreater(dist[a, d], 20.0)


if __name__ == '__main__':
    unittest.main()