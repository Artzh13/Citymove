"""Алгоритми для всіх пар зупинок на статичній матриці."""

import heapq
import time
from abc import ABC, abstractmethod
from collections.abc import Sequence

import numpy as np

from .. import domain
from .matrices import build_travel_time_matrix


def floyd_warshall_matrix(
    dist_matrix: np.ndarray, *, dtype: type[np.floating] = np.float64
) -> np.ndarray:
    """
    Обчислює матрицю найкоротших шляхів між усіма парами вершин
    векторизованим алгоритмом Флойда–Воршелла.

    :param dist_matrix: квадратна матриця (N×N) початкових ваг без від'ємних значень
    :param dtype: тип матриці результату, за замовчуванням float64
    :return: нова матриця (N×N) найкоротших відстаней
    :raises ValueError: якщо форма або ваги некоректні чи dtype не є дійсним типом з комою
    """
    if dist_matrix.ndim != 2 or dist_matrix.shape[0] != dist_matrix.shape[1]:
        raise ValueError("Матриця відстаней має бути квадратною (N×N).")
    if np.any(dist_matrix < 0):
        raise ValueError("Матриця відстаней не може містити від'ємні ваги.")
    if not np.issubdtype(dtype, np.floating):
        raise ValueError("Матриця результату має підтримувати дробові значення та нескінченність.")

    dist = dist_matrix.astype(dtype, copy=True)
    through_k = np.empty_like(dist)
    for k in range(len(dist)):
        np.add(dist[:, k:k + 1], dist[k:k + 1, :], out=through_k)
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


class AllPairsShortestPaths(ABC):
    """Інтерфейс алгоритму найкоротших шляхів для статичної матриці."""

    name: str

    @abstractmethod
    def compute(self, matrix: np.ndarray) -> np.ndarray:
        """Повертає матрицю відстаней між усіма парами зупинок."""


class FloydWarshall(AllPairsShortestPaths):
    """Векторизована стратегія Флойда–Воршелла."""

    name = "Флойд–Воршелл"

    def __init__(self, dtype: type[np.floating] = np.float64) -> None:
        self.dtype = dtype

    def compute(self, matrix: np.ndarray) -> np.ndarray:
        """Застосовує наявну реалізацію Флойда–Воршелла."""
        return floyd_warshall_matrix(matrix, dtype=self.dtype)


class RepeatedDijkstra(AllPairsShortestPaths):
    """Стратегія з окремим запуском Дейкстри для кожної вершини."""

    name = "Дейкстра × N"

    def compute(self, matrix: np.ndarray) -> np.ndarray:
        """Застосовує наявну реалізацію багаторазової Дейкстри."""
        return dijkstra_matrix(matrix)


def compare(matrix: np.ndarray, strategies: Sequence[AllPairsShortestPaths], *,
            exact: bool = False) -> tuple[dict[str, float], bool]:
    """Вимірює стратегії на спільній матриці та перевіряє збіг їхніх результатів."""
    if not strategies:
        raise ValueError("Потрібна щонайменше одна стратегія.")
    times: dict[str, float] = {}
    reference = None
    same = True
    for strategy in strategies:
        started = time.perf_counter()
        result = strategy.compute(matrix)
        times[strategy.name] = time.perf_counter() - started
        if reference is None:
            reference = result
        elif exact:
            same = same and bool(np.array_equal(reference, result))
        else:
            same = same and bool(np.allclose(reference, result, rtol=1e-12, atol=0))
        del result
    return times, same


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
    _, base = build_travel_time_matrix(network)
    t0 = time.perf_counter()
    fw_dist = floyd_warshall_matrix(base)
    fw_time = time.perf_counter() - t0

    t1 = time.perf_counter()
    dj_dist = dijkstra_matrix(base)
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
