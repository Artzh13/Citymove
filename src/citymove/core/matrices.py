"""Матриці суміжності й часу переїзду для транспортного графа."""

from math import isfinite

import numpy as np

from ..domain import Network, Stop
from .graph import TransportGraph


def adjacency_matrix(graph: TransportGraph) -> np.ndarray:
    """Будує бінарну матрицю прямих перегонів без петель."""
    size = len(graph.stop_ids)
    matrix = np.zeros((size, size), dtype=np.float64)
    for source, edges in enumerate(graph.rides):
        matrix[source, [target for _, _, _, target in edges if source != target]] = 1.0
    return matrix


def travel_time_matrix(graph: TransportGraph) -> np.ndarray:
    """Повертає мінімальний час прямого перегону або inf, якщо перегону немає."""
    size = len(graph.stop_ids)
    matrix = np.full((size, size), np.inf)
    np.fill_diagonal(matrix, 0.0)
    segments = [(source, target, duration) for source, edges in enumerate(graph.rides)
                for _, duration, _, target in edges if duration >= 0]
    if segments:
        sources, targets, durations = zip(*segments)
        np.minimum.at(matrix, (sources, targets), durations)
    return matrix


def build_adjacency_matrix(network: Network) -> tuple[dict[str, int], np.ndarray]:
    """Зберігає старий виклик матриці суміжності через Network."""
    graph = TransportGraph(network)
    return graph.stop_to_idx, adjacency_matrix(graph)


def build_travel_time_matrix(network: Network,
                             weekday: int | None = None) -> tuple[dict[str, int], np.ndarray]:
    """Зберігає старий виклик матриці прямих часів через Network."""
    graph = TransportGraph(network, weekday=weekday)
    return graph.stop_to_idx, travel_time_matrix(graph)


def walking_matrix(stops: list[Stop], max_m: float, speed_kmh: float) -> np.ndarray:
    """Рахує хвилини ходьби за гаверсинусом. Пари за межами max_m отримують inf."""
    if not isfinite(speed_kmh) or not isfinite(max_m) or speed_kmh <= 0 or max_m < 0:
        raise ValueError("Швидкість має бути додатною, а max_m — невід'ємною.")
    lat = np.radians([s.lat for s in stops])
    lon = np.radians([s.lon for s in stops])
    h = (np.sin((lat[:, None] - lat[None, :]) / 2) ** 2
         + np.cos(lat[:, None]) * np.cos(lat[None, :])
         * np.sin((lon[:, None] - lon[None, :]) / 2) ** 2)
    dist = 2 * 6_371_000 * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))
    minutes = dist / (speed_kmh * 1000 / 60)
    minutes[dist > max_m] = np.inf
    return minutes
