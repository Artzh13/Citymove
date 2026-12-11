"""Заміри двох алгоритмів на однакових статичних матрицях перегонів."""

from collections.abc import Mapping
from typing import TypedDict

import numpy as np

from ..domain import Network
from .allpairs import FloydWarshall, RepeatedDijkstra, compare
from .matrices import build_travel_time_matrix


class BenchmarkRow(TypedDict):
    stops: int
    algorithm: str
    seconds: float
    same: bool


def run_benchmark(networks: Mapping[int, Network]) -> list[BenchmarkRow]:
    """Повертає по одному рядку на алгоритм для кожної мережі.

    Матриця прямих перегонів будується один раз і не входить у заміри.
    Порожній набір або розмір, що не відповідає мережі, викликає ValueError.
    """
    if not networks:
        raise ValueError("Потрібна щонайменше одна мережа для бенчмарку.")

    rows: list[BenchmarkRow] = []
    for size, network in sorted(networks.items()):
        if size < 1 or size != len(network):
            raise ValueError(f"Очікувалось {size} зупинок, у мережі {len(network)}.")
        _, base = build_travel_time_matrix(network)
        weights = base[np.isfinite(base)]
        integer_weights = bool(np.all(weights == np.floor(weights)))
        # Шлях без циклів має щонайбільше size - 1 ребер. float32 точно зберігає цілі до 2**24.
        exact_float32 = integer_weights and weights.max() * (size - 1) <= 2**24
        dtype = np.float32 if exact_float32 else np.float64
        del weights
        base = base.astype(dtype, copy=False)

        times, same = compare(base, (FloydWarshall(dtype), RepeatedDijkstra()), exact=integer_weights)
        rows.extend({"stops": size, "algorithm": name, "seconds": seconds, "same": same}
                    for name, seconds in times.items())
        del base
    return rows
