"""Спільні фабрики та фікстури для тестів."""

from pathlib import Path

from src.citymove import domain
from src.citymove.core import (
    average_shortest_path_length,
    degree_centrality,
    network_diameter,
    shortest_path_from,
)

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


def make_walking_transfer_network() -> domain.Network:
    """Два рейси, які сполучені лише переходом між зупинками B і C."""
    network = domain.Network()
    for sid, lat in (("A", 50.0), ("B", 50.02), ("C", 50.02), ("D", 50.04)):
        network.add_node(domain.Stop(sid, sid, lat, 30.0))
    for tid, origin, target, depart, arrive in (
        ("t1", "A", "B", 480, 490), ("t2", "C", "D", 495, 505)
    ):
        route = domain.Route(tid, tid, domain.Bus(), [origin, target])
        network.add_route(route)
        network.add_trip(domain.Trip(tid, route, depart, "daily", [
            (origin, depart, depart), (target, arrive, arrive),
        ]))
    return network


def generate_radial_ring_network() -> domain.Network:
    """Створює малу детерміновану тестову мережу.

    Структура:
    - Центральна зупинка "C".
    - Чотири периферійні зупинки "R1"–"R4", підключені до "C" (радіальні маршрути).
    - Кільце, що з’єднує периферії у порядку і повертає до "R1".

    Всі рейси відправляються у хвилині 600, а кожен сегмент триває 5 хвилин.
    Повертає повністю заповнений об’єкт :class:`domain.Network`.
    """
    net = domain.Network()
    # додаємо зупинки
    for sid, name, lat, lon in [
        ("C", "Center", 0.0, 0.0),
        ("R1", "Peripheral 1", 0.0, 1.0),
        ("R2", "Peripheral 2", 1.0, 1.0),
        ("R3", "Peripheral 3", 1.0, 0.0),
        ("R4", "Peripheral 4", 0.5, -0.5),
    ]:
        net.add_node(domain.Stop(sid, name, lat, lon))

    # Радіальні маршрути C‑Ri
    for i, rid in enumerate(["R1", "R2", "R3", "R4"], start=1):
        route_id = f"radial{i}"
        route = domain.Route(route_id, f"Radial {i}", domain.Bus(), ["C", rid])
        net.add_route(route)
        trip_id = f"t_radial{i}"
        net.add_trip(domain.Trip(
            trip_id, route, 600, "weekday", [
                ("C", 600, 600),
                (rid, 605 if rid != "R3" else 610, 605 if rid != "R3" else 610),
            ]
        ))

    # Ring route R1‑R2‑R3‑R4‑R1
    ring_route = domain.Route("ring", "Ring", domain.Bus(), ["R1", "R2", "R3", "R4", "R1"])
    net.add_route(ring_route)
    net.add_trip(domain.Trip(
        "t_ring", ring_route, 610, "weekday", [
            ("R1", 610, 610),
            ("R2", 615, 615),
            ("R3", 620, 620),
            ("R4", 625, 625),
            ("R1", 630, 630),
        ]
    ))
    return net

def verify_synthetic_network() -> dict[str, bool]:
    """Виконує набір перевірок синтетичної бенчмаркової мережі.

    Повертає словник: назва перевірки → результат.
    """
    net = generate_radial_ring_network()
    results: dict[str, bool] = {}
    results["direct_via_ring"] = (
        shortest_path_from(net, "C", "R3", 600.0) == 610.0
    )
    results["penalty_no_change"] = (
        shortest_path_from(net, "C", "R3", 600.0, penalty=5.0) == 610.0
    )
    deg = degree_centrality(net, normalized=False)
    results["centrality_C"] = deg["C"] == 4.0
    results["centrality_R1"] = deg["R1"] == 3.0
    results["diameter"] = network_diameter(net) == 2
    results["avg_path"] = abs(average_shortest_path_length(net) - 1.2) < 1e-6
    return results

def generate_transfer_benchmark_network() -> domain.Network:
    """Створює синтетичну мережу для тестування чутливості Дейкстри до штрафу за пересадку.

    Містить:
    - Прямий повільний рейс A -> B -> C -> D (тривалість 30 хв).
    - Два швидкі експрес-рейси A -> B (8 хв) та B -> D (8 хв) з можливістю пересадки у вузлі B.
    - Ізольовану зупинку "ISO" для тестування недосяжності.
    """
    net = domain.Network(transfer_time=2)
    for sid, name in [("A", "Старт"), ("B", "Пересадка"), ("C", "Проміжна"), ("D", "Фініш"), ("ISO", "Ізольована")]:
        net.add_node(domain.Stop(sid, name, 0.0, 0.0))

    # 1. Прямий маршрут A -> B -> C -> D
    r_direct = domain.Route("r_direct", "Direct Bus", domain.Bus(), ["A", "B", "C", "D"])
    net.add_route(r_direct)
    net.add_trip(domain.Trip(
        "t_direct", r_direct, 600, "daily",
        [("A", 600, 600), ("B", 610, 610), ("C", 620, 620), ("D", 630, 630)],
    ))

    # 2. Експрес 1: A -> B
    r_exp1 = domain.Route("r_exp1", "Express 1", domain.Bus(), ["A", "B"])
    net.add_route(r_exp1)
    net.add_trip(domain.Trip(
        "t_exp1", r_exp1, 600, "daily",
        [("A", 600, 600), ("B", 608, 608)],
    ))

    # 3. Експрес 2: B -> D
    r_exp2 = domain.Route("r_exp2", "Express 2", domain.Bus(), ["B", "D"])
    net.add_route(r_exp2)
    net.add_trip(domain.Trip(
        "t_exp2", r_exp2, 610, "daily",
        [("B", 610, 610), ("D", 618, 618)],
    ))

    return net
