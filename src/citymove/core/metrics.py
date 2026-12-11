"""Ступенева центральність і топологічні відстані."""

from collections import deque

from .. import domain


def _bfs_distances(adj: dict[str, set[str]], source: str) -> dict[str, int]:
    distances = {source: 0}
    queue = deque([source])
    while queue:
        current = queue.popleft()
        for neighbor in adj[current]:
            if neighbor not in distances:
                distances[neighbor] = distances[current] + 1
                queue.append(neighbor)
    return distances


def _path_stats(adj: dict[str, set[str]]) -> tuple[int, int, int]:
    diameter = total = pairs = 0
    for source in adj:
        distances = _bfs_distances(adj, source)
        diameter = max(diameter, max(distances.values()))
        total += sum(distances.values())
        pairs += len(distances) - 1
    return diameter, total, pairs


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
    diameter, _, pairs = _path_stats(adj)
    if pairs < len(adj) * (len(adj) - 1) and not ignore_disconnected:
        return float('inf')
    return diameter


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
    _, total_dist, total_pairs = _path_stats(adj)
    expected_pairs = len(adj) * (len(adj) - 1)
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
    topology = get_network_topology(network)
    denominator = max(1, len(topology) - 1)
    centr = {stop: len(neighbors) / denominator if len(topology) > 1 else 0.0
             for stop, neighbors in topology.items()}
    diam, total_dist, pairs = _path_stats(topology)
    avg_len = total_dist / pairs if pairs else 0.0

    return {
        "degree_centrality": centr,
        "diameter": diam,
        "average_path_length": avg_len,
    }
