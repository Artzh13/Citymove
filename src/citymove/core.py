import heapq
import time
import numpy as np
from dataclasses import dataclass, field
from . import domain


INF: float = 1e18

# граф[cur_idx] = [(час_відправлення, час_в_дорозі, індекс_рейсу, індекс_наступної_зупинки), ...]
Graph = list[list[tuple[float, float, int, int]]]


def active_trips(network: domain.Network, weekday: int | None = None) -> list[domain.Trip]:
    """
    Рейси, що курсують у день тижня weekday (0 — понеділок, 6 — неділя) за network.calendar.
    weekday=None — усі рейси без фільтра.

    Винятки:
        ValueError: якщо weekday не з діапазону 0..6.
    """
    if weekday is None:
        return list(network.trips.values())
    if weekday not in range(7):
        raise ValueError("День тижня має бути від 0 (понеділок) до 6 (неділя).")
    return [trip for trip in network.trips.values()
            if network.calendar.is_active(trip.service_id, weekday)]


def build_graph(network: domain.Network,
                weekday: int | None = None) -> tuple[dict[str, int], int, Graph]:
    """
    Будує граф пересадок та поїздок на основі рейсів (Trip) з мережі.
    Якщо задано weekday, у граф потрапляють лише рейси, активні в цей день.

    Повертає кортеж (stop_to_idx, M, graph), де:
        stop_to_idx - мапінг ID зупинки -> індекс,
        M - кількість рейсів,
        graph - масив суміжності:
            graph[cur_idx] = [(departure_time, travel_time, trip_idx, next_stop_idx), ...]
    """
    # Отримуємо всі зупинки та створюємо мапінг назва/ID -> індекс для швидкого доступу
    stop_ids = list(network.stops.keys())
    stop_to_idx = {stop_id: idx for idx, stop_id in enumerate(stop_ids)}
    N = len(stop_ids)

    # Індексація рейсів (Trip) для використання у станах Дейкстри
    trip_ids = list(network.trips.keys())
    trip_to_idx = {trip_id: idx for idx, trip_id in enumerate(trip_ids)}
    M = len(trip_ids)

    # Масив суміжності графа (формат описаний у Graph)
    graph: Graph = [[] for _ in range(N)]

    # Індекси рейсів лишаються спільними для всіх днів, фільтр лише пропускає ребра
    for trip in active_trips(network, weekday):
        trip_idx = trip_to_idx[trip.trip_id]
        # list[tuple[str, int, int]] -> (stop_id, arrival_min, departure_min)
        stop_times = trip.stop_times

        for j in range(len(stop_times) - 1):
            cur_stop_id, _, dep_cur = stop_times[j]
            next_stop_id, arr_next, _ = stop_times[j + 1]

            if cur_stop_id not in stop_to_idx or next_stop_id not in stop_to_idx:
                continue

            cur_idx = stop_to_idx[cur_stop_id]
            next_idx = stop_to_idx[next_stop_id]

            # Час у дорозі між зупинками рейсу
            travel_min = arr_next - dep_cur

            # Додаємо ребро до графа
            edge = (float(dep_cur), float(travel_min), trip_idx, next_idx)
            graph[cur_idx].append(edge)

    # Сортуємо ребра для кожної зупинки за часом відправлення
    for i in range(N):
        graph[i].sort(key=lambda x: x[0])

    return stop_to_idx, M, graph


@dataclass
class Journey:
    """
    Результат пошуку маршруту.

    Атрибути:
        cost: узагальнений час = фактичне прибуття + штрафи за всі пересадки (хв).
        arrival: фактичний час прибуття на кінцеву зупинку (хв від опівночі).
        transfers: кількість пересадок між рейсами.
        legs: ділянки поїздки одним рейсом у форматі
            (trip_id, from_stop_id, to_stop_id, departure_min, arrival_min).
    """
    cost: float
    arrival: float
    transfers: int
    legs: list[tuple[str, str, str, float, float]] = field(default_factory=list)


# Стан Дейкстри: (індекс зупинки, індекс рейсу); індекс рейсу M - "ще не сів у транспорт"
State = tuple[int, int]


def find_journey(network: domain.Network, start_stop_id: str, end_stop_id: str,
                 time_0: float, penalty: float = 0, weekday: int | None = None) -> Journey:
    """
    Дейкстра за розкладом зі штрафом `penalty` хвилин за кожну пересадку між рейсами.
    weekday обмежує пошук рейсами, що курсують у цей день (None — усі рейси).

    Штраф впливає лише на вартість (cost), а можливість сісти на рейс перевіряється
    за фактичним часом перебування на зупинці. Тому після пересадки можна їхати
    тим самим рейсом далі, а оптимальний шлях мінімізує "час + штрафи".

    Винятки:
        ValueError: якщо штраф від'ємний.
        StopNotFoundError: якщо зупинки немає в мережі.
        RouteNotFoundError: якщо кінцева зупинка недосяжна.
    """
    if penalty < 0:
        raise ValueError("Штраф за пересадку не може бути від'ємним.")

    stop_to_idx, M, graph = build_graph(network, weekday)
    if start_stop_id not in stop_to_idx or end_stop_id not in stop_to_idx:
        raise domain.StopNotFoundError("Одна з зупинок не знайдена в мережі.")

    idx_to_stop = list(stop_to_idx)
    trip_ids = list(network.trips)
    st, en = stop_to_idx[start_stop_id], stop_to_idx[end_stop_id]

    # Словники замість матриці N x (M + 1): на реальному GTFS матриця не влазить у пам'ять
    best: dict[State, float] = {(st, M): time_0}
    # parent[стан] = (попередній стан, час відправлення, час прибуття)
    parent: dict[State, tuple[State, float, float]] = {}
    # (cost, фактичний час, зупинка, рейс)
    queue: list[tuple[float, float, int, int]] = [(time_0, time_0, st, M)]

    while queue:
        cost, now, stop, trip = heapq.heappop(queue)
        if cost > best.get((stop, trip), INF):
            continue
        if stop == en:
            return _build_journey(parent, (stop, trip), cost, now, idx_to_stop, trip_ids)

        for dep_time, travel_time, trip_idx, nxt in graph[stop]:
            # Транспорт уже відійшов або некоректні дані (від'ємний час у дорозі)
            if dep_time < now or travel_time < 0:
                continue

            arrive = dep_time + travel_time
            is_transfer = trip != M and trip_idx != trip
            new_cost = cost + (arrive - now) + (penalty if is_transfer else 0)

            state = (nxt, trip_idx)
            if new_cost < best.get(state, INF):
                best[state] = new_cost
                parent[state] = ((stop, trip), dep_time, arrive)
                heapq.heappush(queue, (new_cost, arrive, nxt, trip_idx))

    raise domain.RouteNotFoundError(start_stop_id, end_stop_id)


def _build_journey(parent: dict[State, tuple[State, float, float]], state: State,
                   cost: float, arrival: float, idx_to_stop: list[str],
                   trip_ids: list[str]) -> Journey:
    """Відновлює шлях за масивом предків і групує перегони одного рейсу в ділянки (legs)."""
    hops = []
    while state in parent:
        prev, dep_time, arr_time = parent[state]
        hops.append((trip_ids[state[1]], idx_to_stop[prev[0]], idx_to_stop[state[0]], dep_time, arr_time))
        state = prev
    hops.reverse()

    legs: list[tuple[str, str, str, float, float]] = []
    for trip_id, frm, to, dep_time, arr_time in hops:
        if legs and legs[-1][0] == trip_id:
            legs[-1] = (trip_id, legs[-1][1], to, legs[-1][3], arr_time)
        else:
            legs.append((trip_id, frm, to, dep_time, arr_time))

    return Journey(cost=cost, arrival=arrival, transfers=max(len(legs) - 1, 0), legs=legs)


def shortest_path_from(network: domain.Network, start_stop_id: str, end_stop_id: str,
                       time_0: float, penalty: float = 0) -> float:
    """
    Знаходить найкращий час прибуття з урахуванням розкладу рейсів та пересадок.

    Повертає узагальнений час (прибуття + penalty * кількість пересадок).
    Деталі маршруту доступні через find_journey().
    """
    return find_journey(network, start_stop_id, end_stop_id, time_0, penalty).cost


def get_network_topology(network: domain.Network, directed: bool = False) -> dict[str, set[str]]:
    """
    Побудова топологічного графа суміжності зупинок на основі рейсів, маршрутів та ребер.

    :param network: екземпляр Network.
    :param directed: чи зберігати напрямок руху (орієнтований граф).
    :return: словник {stop_id: set_of_neighbor_stop_ids}.
    """
    adj: dict[str, set[str]] = {stop_id: set() for stop_id in network.stops}

    # Збираємо сусідні зупинки з рейсів (Trips)
    for trip in network.trips.values():
        stop_times = trip.stop_times
        for j in range(len(stop_times) - 1):
            u = stop_times[j][0]
            v = stop_times[j + 1][0]
            if u in adj and v in adj:
                adj[u].add(v)
                if not directed:
                    adj[v].add(u)

    # Збираємо сусідні зупинки з маршрутів (Routes)
    for route in network.routes.values():
        stops = route.stops
        for j in range(len(stops) - 1):
            u = stops[j]
            v = stops[j + 1]
            if u in adj and v in adj:
                adj[u].add(v)
                if not directed:
                    adj[v].add(u)

    # Збираємо сусідні зупинки зі списку ребер Network.edges
    for u, edges in network.edges.items():
        if u not in adj:
            continue
        for edge in edges:
            v = edge[0]
            if v in adj:
                adj[u].add(v)
                if not directed:
                    adj[v].add(u)

    return adj


def degree_centrality(network: domain.Network, normalized: bool = True,
                      directed: bool = False) -> dict[str, float]:
    """
    Розраховує ступеневу центральність (degree centrality) для кожної зупинки в мережі.

    :param network: екземпляр Network.
    :param normalized: якщо True, ділить степінь вершини на (N - 1).
    :param directed: чи враховувати граф як орієнтований.
    :return: словник {stop_id: centrality_score}.
    """
    adj = get_network_topology(network, directed=directed)
    n = len(adj)
    if n <= 1:
        return {stop_id: 0.0 for stop_id in adj}

    denom = float(n - 1) if normalized else 1.0
    return {stop_id: len(neighbors) / denom for stop_id, neighbors in adj.items()}


def network_diameter(network: domain.Network, directed: bool = False,
                     ignore_disconnected: bool = False) -> int | float:
    """
    Розраховує діаметр мережі — максимальну найкоротшу топологічну відстань між парою зупинок.

    :param network: екземпляр Network.
    :param directed: чи розраховувати як орієнтований граф.
    :param ignore_disconnected: якщо True, обчислює максимальний діаметр серед зв'язних компонент.
                                 Якщо False, для незв'язної мережі повертає float('inf').
    :return: діаметр мережі (кількість перегонів).
    """
    adj = get_network_topology(network, directed=directed)
    n = len(adj)
    if n <= 1:
        return 0

    max_dist = 0
    total_reachable_pairs = 0

    for start_node in adj:
        visited = {start_node: 0}
        queue = [start_node]

        while queue:
            curr = queue.pop(0)
            d = visited[curr]
            for nxt in adj[curr]:
                if nxt not in visited:
                    visited[nxt] = d + 1
                    queue.append(nxt)

        total_reachable_pairs += (len(visited) - 1)

        for target_node, d in visited.items():
            if target_node != start_node and d > max_dist:
                max_dist = d

    is_connected = (total_reachable_pairs == n * (n - 1))
    if not is_connected and not ignore_disconnected:
        return float('inf')

    return max_dist


def average_shortest_path_length(network: domain.Network, directed: bool = False,
                                 ignore_disconnected: bool = False) -> float:
    """
    Розраховує середню довжину найкоротшого шляху (у перегонах) між усіма парами зупинок.

    :param network: екземпляр Network.
    :param directed: чи розраховувати як орієнтований граф.
    :param ignore_disconnected: якщо True, рахує середню довжину лише для досяжних пар.
                                 Якщо False, для незв'язної мережі викидає DisconnectedNetworkError.
    :return: середня довжина найкоротшого шляху.
    :raises DisconnectedNetworkError: якщо мережа незв'язна та ignore_disconnected=False.
    """
    adj = get_network_topology(network, directed=directed)
    n = len(adj)
    if n <= 1:
        return 0.0

    total_dist = 0
    total_pairs = 0

    for start_node in adj:
        visited = {start_node: 0}
        queue = [start_node]

        while queue:
            curr = queue.pop(0)
            d = visited[curr]
            for nxt in adj[curr]:
                if nxt not in visited:
                    visited[nxt] = d + 1
                    queue.append(nxt)

        for target_node, d in visited.items():
            if target_node != start_node:
                total_dist += d
                total_pairs += 1

    expected_pairs = n * (n - 1)
    if total_pairs < expected_pairs and not ignore_disconnected:
        raise domain.DisconnectedNetworkError(
            f"Мережа незв'язна: знайдено лише {total_pairs} з {expected_pairs} можливих шляхів."
        )

    if total_pairs == 0:
        return 0.0

    return total_dist / total_pairs


def calculate_network_metrics(network: domain.Network) -> dict[str, float | dict[str, float]]:
    """
    Обчислює комплексні топологічні метрики мережі:
    ступеневу центральність зупинок, діаметр та середню довжину шляху.
    """
    centr = degree_centrality(network)
    diam = network_diameter(network, ignore_disconnected=True)
    avg_len = average_shortest_path_length(network, ignore_disconnected=True)

    return {
        "degree_centrality": centr,
        "diameter": diam,
        "average_path_length": avg_len,
    }


def build_adjacency_matrix(network: domain.Network,) -> tuple[dict[str, int], np.ndarray]:
    """
    Будує бінарну матрицю суміжності (N×N) засобами NumPy.
    Елемент matrix[i, j] = 1.0 якщо існує хоча б один рейс,
    що має прямий перегін зі зупинки i до зупинки j.
    Петлі (i == j) залишаються 0.
    Параметри:
        network: екземпляр Network з заповненими trips та stops.
    Повертає:
        (stop_to_idx, matrix):
            stop_to_idx — маппінг stop_id -> рядковий індекс у матриці,
            matrix — np.ndarray форми (N, N), dtype=float64.
    """
    stop_ids = list(network.stops.keys())
    stop_to_idx = {sid: i for i, sid in enumerate(stop_ids)}
    N = len(stop_ids)
    
    matrix = np.zeros((N, N), dtype=np.float64)
    for trip in network.trips.values():
        stop_times = trip.stop_times
        for j in range(len(stop_times) - 1):
            u_id = stop_times[j][0]
            v_id = stop_times[j + 1][0]
            if u_id in stop_to_idx and v_id in stop_to_idx:
                u = stop_to_idx[u_id]
                v = stop_to_idx[v_id]
                # Присвоєння через числові індекси — O(1), без пошуку по словнику
                matrix[u, v] = 1.0
    return stop_to_idx, matrix


def build_travel_time_matrix(network: domain.Network,
                            weekday: int | None = None) -> tuple[dict[str, int], np.ndarray]:
    """
    Будує матрицю мінімальних часів переїзду (N×N) засобами NumPy.
    Якщо задано weekday, враховуються лише рейси, активні в цей день.
    Елемент matrix[i, j] = мінімальний час у хвилинах між зупинками i та j
    за прямим перегоном хоча б одного рейсу. Якщо прямого перегону немає —
    значення залишається np.inf.
    Діагональ matrix[i, i] = 0.0.
    Алгоритм:
        Для кожного рейсу обходимо всі пари суміжних зупинок.
        travel_time = arrival[j+1] - departure[j].
        У матрицю записуємо мінімум по всіх рейсах: np.minimum.
    Параметри:
        network: екземпляр Network з заповненими trips та stops.
    Повертає:
        (stop_to_idx, matrix):
            stop_to_idx — маппінг stop_id -> рядковий індекс,
            matrix — np.ndarray форми (N, N), dtype=float64.
    """
    stop_ids = list(network.stops.keys())
    stop_to_idx = {sid: i for i, sid in enumerate(stop_ids)}
    N = len(stop_ids)
    # np.full заповнює масив заданим значенням — тут np.inf
    # np.inf — спеціальна константа "нескінченність" у float64
    matrix = np.full((N, N), np.inf, dtype=np.float64)
    # Відстань від вершини до себе = 0 (як у матриці відстаней)
    # np.fill_diagonal — векторна операція, швидше ніж цикл по діагоналі
    np.fill_diagonal(matrix, 0.0)
    for trip in active_trips(network, weekday):
        stop_times = trip.stop_times
        for j in range(len(stop_times) - 1):
            u_id, _, dep = stop_times[j] #u_id - ID поточної зупинки;час прибуття на поточну зупинку — нам не треба, тому "_"
            v_id, arr, _ = stop_times[j + 1] #v_id - ID наступної зупинки; час відправлення з наступної — не треба, тому "_"
            if u_id not in stop_to_idx or v_id not in stop_to_idx:
                continue
            travel = float(arr - dep)
            if travel < 0:
                # Некоректні дані — пропускаємо
                continue
            u = stop_to_idx[u_id] #Числовий індекс u_id у матриці (0)
            v = stop_to_idx[v_id] #Числовий індекс v_id у матриці (1)
            # Зберігаємо МІНІМАЛЬНИЙ час серед усіх рейсів на цьому перегоні
            # Це ключовий момент: між двома зупинками може бути кілька рейсів
            if travel < matrix[u, v]:
                matrix[u, v] = travel
    return stop_to_idx, matrix



class TransportRouter:
    """Клас для роботи з графом та пошуку найкоротшого шляху на основі мережі."""

    def __init__(self, network: domain.Network, transfer_penalty: float = 5.0,
                 weekday: int | None = None) -> None:
        self.network = network
        self.transfer_penalty = transfer_penalty
        self.weekday = weekday

    def shortest_path_from(self, start_stop_id: str, end_stop_id: str,
                           time_0: float, penalty: float | None = None) -> float:
        eff_penalty = self.transfer_penalty if penalty is None else penalty
        return find_journey(self.network, start_stop_id, end_stop_id, time_0,
                            eff_penalty, self.weekday).cost

    def degree_centrality(self, normalized: bool = True, directed: bool = False) -> dict[str, float]:
        return degree_centrality(self.network, normalized=normalized, directed=directed)

    def network_diameter(self, directed: bool = False, ignore_disconnected: bool = False) -> int | float:
        return network_diameter(self.network, directed=directed, ignore_disconnected=ignore_disconnected)

    def average_shortest_path_length(self, directed: bool = False, ignore_disconnected: bool = False) -> float:
        return average_shortest_path_length(self.network, directed=directed, ignore_disconnected=ignore_disconnected)

    def network_metrics(self) -> dict[str, float | dict[str, float]]:
        return calculate_network_metrics(self.network)

# Генератор синтетичного бенчмарку
def generate_radial_ring_network() -> domain.Network:
    """Створює детерміновану малій тестовій мережі.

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
        net.stops[sid] = domain.Stop(sid, name, lat, lon)

    # Радіальні маршрути C‑Ri
    for i, rid in enumerate(["R1", "R2", "R3", "R4"], start=1):
        route_id = f"radial{i}"
        route = domain.Route(route_id, f"Radial {i}", domain.Bus(), ["C", rid])
        net.routes[route_id] = route
        trip_id = f"t_radial{i}"
        net.trips[trip_id] = domain.Trip(
            trip_id, route, 600, "weekday", [
                ("C", 600, 600),
                (rid, 605 if rid != "R3" else 610, 605 if rid != "R3" else 610),
            ]
        )

    # Ring route R1‑R2‑R3‑R4‑R1
    ring_route = domain.Route("ring", "Ring", domain.Bus(), ["R1", "R2", "R3", "R4", "R1"])
    net.routes["ring"] = ring_route
    net.trips["t_ring"] = domain.Trip(
        "t_ring", ring_route, 610, "weekday", [
            ("R1", 610, 610),
            ("R2", 615, 615),
            ("R3", 620, 620),
            ("R4", 625, 625),
            ("R1", 630, 630),
        ]
    )
    return net

def verify_synthetic_network() -> dict[str, bool]:
    """Виконує набір перевірок синтетичної бенчмаркової мережі.

    Повертає словник: назва перевірки → "True"/"False". У випадку правильної реалізації усі значення мають бути "True".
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
        net.stops[sid] = domain.Stop(sid, name, 0.0, 0.0)

    # 1. Прямий маршрут A -> B -> C -> D
    r_direct = domain.Route("r_direct", "Direct Bus", domain.Bus(), ["A", "B", "C", "D"])
    net.routes["r_direct"] = r_direct
    net.trips["t_direct"] = domain.Trip(
        "t_direct", r_direct, 600, "daily",
        [("A", 600, 600), ("B", 610, 610), ("C", 620, 620), ("D", 630, 630)],
    )

    # 2. Експрес 1: A -> B
    r_exp1 = domain.Route("r_exp1", "Express 1", domain.Bus(), ["A", "B"])
    net.routes["r_exp1"] = r_exp1
    net.trips["t_exp1"] = domain.Trip(
        "t_exp1", r_exp1, 600, "daily",
        [("A", 600, 600), ("B", 608, 608)],
    )

    # 3. Експрес 2: B -> D
    r_exp2 = domain.Route("r_exp2", "Express 2", domain.Bus(), ["B", "D"])
    net.routes["r_exp2"] = r_exp2
    net.trips["t_exp2"] = domain.Trip(
        "t_exp2", r_exp2, 610, "daily",
        [("B", 610, 610), ("D", 618, 618)],
    )

    return net


def format_benchmark_report(network: domain.Network | None = None) -> str:
    """Генерує текстовий підсумковий звіт верифікації ядра Дейкстри для Демонстрації 1."""
    net = network if network is not None else generate_radial_ring_network()
    bench_results = verify_synthetic_network()
    t_net = generate_transfer_benchmark_network()

    j_cheap = find_journey(t_net, "A", "D", 600.0, penalty=0.0)
    j_penalized = find_journey(t_net, "A", "D", 600.0, penalty=15.0)

    lines = [
        "=" * 60,
        "   МІСТОРУХ — РЕЗУЛЬТАТИ ВЕРИФІКАЦІЇ ЯДРА (ДЕМО 1)",
        "=" * 60,
        "1. Базова синтетична мережа (Radial-Ring):",
    ]
    for check_name, status in bench_results.items():
        mark = "[OK]" if status else "[FAIL]"
        lines.append(f"   - {check_name:<22}: {mark}")

    lines.extend([
        "-" * 60,
        "2. Тест чутливості до штрафу за пересадку (A -> D):",
        f"   - Без штрафу (penalty=0.0) : час={j_cheap.arrival:.1f} хв, вартість={j_cheap.cost:.1f}, пересадок={j_cheap.transfers}",
        f"   - Зі штрафом (penalty=15.0): час={j_penalized.arrival:.1f} хв, вартість={j_penalized.cost:.1f}, пересадок={j_penalized.transfers}",
        f"   - Перемикання маршруту      : {'[OK] успішно' if j_cheap.transfers == 1 and j_penalized.transfers == 0 else '[FAIL]'}",
        "=" * 60,
    ])
    return "\n".join(lines)

def floyd_warshall_matrix(dist_matrix: np.ndarray) -> np.ndarray:
    """
    Обчислює матрицю найкоротших шляхів між усіма парами вершин
    векторизованим алгоритмом Флойда–Воршелла.

    :param dist_matrix: квадратна матриця (N×N) початкових ваг без від'ємних значень
    :return: нова матриця (N×N) найкоротших відстаней (dtype=float64)
    :raises ValueError: якщо матриця не двовимірна, не квадратна або містить від'ємні ваги
    """
    if dist_matrix.ndim != 2 or dist_matrix.shape[0] != dist_matrix.shape[1]:
        raise ValueError("Матриця відстаней має бути квадратною (N×N).")
    if np.any(dist_matrix < 0):
        raise ValueError("Матриця відстаней не може містити від'ємні ваги.")

    dist = dist_matrix.astype(np.float64, copy=True)
    n = dist.shape[0]
    for k in range(n):
        # Векторизоване оновлення через broadcasting без зайвих копій
        through_k = dist[:, k:k + 1] + dist[k:k + 1, :]
        np.minimum(dist, through_k, out=dist)
    return dist


def floyd_warshall(network: domain.Network) -> tuple[dict[str, int], np.ndarray]:
    """
    Знаходить найкоротші часи переїзду між усіма парами зупинок мережі
    засобами векторизованого алгоритму Флойда–Воршелла.

    :param network: екземпляр Network із заповненими stops та trips
    :return: кортеж (stop_to_idx, dist_matrix), де dist_matrix має форму (N, N)
    """
    stop_to_idx, base_matrix = build_travel_time_matrix(network)
    return stop_to_idx, floyd_warshall_matrix(base_matrix)


def all_pairs_dijkstra(network: domain.Network) -> tuple[dict[str, int], np.ndarray]:
    """
    Обчислює матрицю найкоротших статичних часів переїзду (N×N)
    багаторазовим запуском алгоритму Дейкстри з кожної зупинки.

    :param network: екземпляр Network із заповненими stops та trips
    :return: кортеж (stop_to_idx, dist_matrix) у тому ж форматі, що й floyd_warshall()
    """
    stop_to_idx, base_matrix = build_travel_time_matrix(network)
    return stop_to_idx, dijkstra_matrix(base_matrix)


def dijkstra_matrix(base_matrix: np.ndarray) -> np.ndarray:
    """
    Дейкстра з кожної вершини по матриці ваг прямих перегонів (inf — ребра немає).

    :param base_matrix: квадратна матриця (N×N) невід'ємних ваг
    :return: нова матриця (N×N) найкоротших відстаней
    """
    n = len(base_matrix)
    adj: list[list[tuple[int, float]]] = [[] for _ in range(n)]

    for u in range(n):
        neighbors = np.flatnonzero(np.isfinite(base_matrix[u]) & (np.arange(n) != u))
        adj[u] = [(int(v), float(base_matrix[u, v])) for v in neighbors]

    dist_matrix = np.full((n, n), np.inf, dtype=np.float64)
    np.fill_diagonal(dist_matrix, 0.0)

    for src in range(n):
        row = dist_matrix[src]
        heap: list[tuple[float, int]] = [(0.0, src)]
        while heap:
            cur_dist, u = heapq.heappop(heap)
            if cur_dist > row[u]:
                continue
            for v, weight in adj[u]:
                cand = cur_dist + weight
                if cand < row[v]:
                    row[v] = cand
                    heapq.heappush(heap, (cand, v))

    return dist_matrix


def compare_floyd_warshall_vs_dijkstra(
    network: domain.Network,
) -> dict[str, float | int | bool]:
    """
    Порівнює векторизований алгоритм Флойда–Воршелла та багаторазовий запуск
    Дейкстри за часом виконання й точністю результатів.

    :param network: екземпляр Network для бенчмарку
    :return: словник із кількістю зупинок, часами роботи (fw_time_sec, dijkstra_time_sec),
             прискоренням (speedup), максимальною похибкою (max_diff) і прапорцем збігу
    """
    t0 = time.perf_counter()
    _, fw_dist = floyd_warshall(network)
    fw_time = time.perf_counter() - t0

    t1 = time.perf_counter()
    _, dj_dist = all_pairs_dijkstra(network)
    dj_time = time.perf_counter() - t1

    inf_match = bool(np.array_equal(np.isinf(fw_dist), np.isinf(dj_dist)))
    finite_mask = np.isfinite(fw_dist) & np.isfinite(dj_dist)
    if np.any(finite_mask):
        max_diff = float(np.max(np.abs(fw_dist[finite_mask] - dj_dist[finite_mask])))
    else:
        max_diff = 0.0

    matrices_match = inf_match and max_diff < 1e-9
    speedup = dj_time / fw_time if fw_time > 0 else 0.0

    return {
        "stops_count": len(network.stops),
        "fw_time_sec": fw_time,
        "dijkstra_time_sec": dj_time,
        "speedup": speedup,
        "max_diff": max_diff,
        "matrices_match": matrices_match,
    }


def walking_matrix(stops: list[domain.Stop], max_m: float, speed_kmh: float) -> np.ndarray:
    """
    Час пішки (хв) між усіма парами зупинок за формулою гаверсинуса, векторизовано.
    Пари, далі за max_m метрів, отримують inf.

    :raises ValueError: якщо швидкість не додатна або max_m від'ємна
    """
    if speed_kmh <= 0 or max_m < 0:
        raise ValueError("Швидкість має бути додатною, а max_m — невід'ємною.")
    lat = np.radians([s.lat for s in stops])
    lon = np.radians([s.lon for s in stops])
    h = (np.sin((lat[:, None] - lat[None, :]) / 2) ** 2
         + np.cos(lat[:, None]) * np.cos(lat[None, :]) * np.sin((lon[:, None] - lon[None, :]) / 2) ** 2)
    dist = 2 * 6_371_000 * np.arcsin(np.sqrt(h))
    minutes = dist / (speed_kmh * 1000 / 60)
    minutes[dist > max_m] = np.inf
    return minutes


def distance_matrix(network: domain.Network, weekday: int | None = None,
                    max_walk_m: float = 0.0, walk_kmh: float = 4.5) -> tuple[dict[str, int], np.ndarray]:
    """
    Статична матриця найкоротших часів (хв) між усіма зупинками: перегони рейсів дня weekday
    плюс пішохідні переходи до max_walk_m метрів. Очікування транспорту не враховується.

    :return: кортеж (stop_to_idx, dist_matrix) у тому ж форматі, що й floyd_warshall()
    """
    stop_to_idx, base = build_travel_time_matrix(network, weekday)
    if max_walk_m > 0:
        np.minimum(base, walking_matrix(list(network.stops.values()), max_walk_m, walk_kmh), out=base)
    return stop_to_idx, dijkstra_matrix(base)


# Межі зон досяжності (хв) для GUI, heatmap і звіту
LIMITS = (15, 30, 45)


def reachability(dist: np.ndarray, minutes: float) -> np.ndarray:
    """Булева маска пар (або зупинок рядка), досяжних не довше ніж за minutes хвилин."""
    if minutes < 0:
        raise ValueError("Ліміт часу не може бути від'ємним.")
    return dist <= minutes


def coverage_from(dist: np.ndarray, source: int,
                  limits: tuple[float, ...] = LIMITS) -> dict[float, float]:
    """Частка зупинок мережі (разом із самою source), досяжних з індексу source за кожен ліміт."""
    return {m: float(reachability(dist[source], m).mean()) for m in limits}


def coverage_all(dist: np.ndarray, limits: tuple[float, ...] = LIMITS) -> dict[float, float]:
    """Середня за всіма зупинками частка мережі, досяжна за кожен ліміт."""
    if dist.size == 0:
        raise ValueError("Матриця відстаней порожня.")
    return {m: float(reachability(dist, m).mean()) for m in limits}


def isochrone_stops(stop_to_idx: dict[str, int], dist: np.ndarray,
                    stop_id: str, minutes: float) -> list[str]:
    """
    Ізохрона: stop_id усіх зупинок, досяжних із stop_id не довше ніж за minutes хвилин.

    :raises StopNotFoundError: якщо зупинки немає в мережі
    """
    if stop_id not in stop_to_idx:
        raise domain.StopNotFoundError(stop_id)
    idx_to_stop = list(stop_to_idx)
    mask = reachability(dist[stop_to_idx[stop_id]], minutes)
    return [idx_to_stop[j] for j in np.flatnonzero(mask)]


if __name__ == "__main__":
    print(format_benchmark_report())
