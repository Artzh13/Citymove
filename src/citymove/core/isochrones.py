"""Зони досяжності та статичні відстані транспортної мережі."""

from collections.abc import Mapping

import numpy as np

from .. import domain
from .allpairs import dijkstra_matrix
from .graph import TransportGraph
from .matrices import travel_time_matrix


def distance_matrix(network: domain.Network, weekday: int | None = None,
                    max_walk_m: float = 0.0, walk_kmh: float = 4.5) -> tuple[dict[str, int], np.ndarray]:
    """Будує статичні відстані з переходами пішки. Очікування транспорту не враховується."""
    graph = TransportGraph(network, max_walk_m, walk_kmh, weekday)
    matrix = travel_time_matrix(graph)
    for source, edges in enumerate(graph.walks):
        for target, duration in edges:
            matrix[source, target] = min(matrix[source, target], duration)
    return graph.stop_to_idx, dijkstra_matrix(matrix)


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


def isochrone_stops(stop_to_idx: Mapping[str, int] | TransportGraph, dist: np.ndarray,
                    stop_id: str, minutes: float) -> list[str]:
    """
    Ізохрона: stop_id усіх зупинок, досяжних із stop_id не довше ніж за minutes хвилин.

    :raises StopNotFoundError: якщо зупинки немає в мережі
    """
    if isinstance(stop_to_idx, TransportGraph):
        stop_to_idx = stop_to_idx.stop_to_idx
    if stop_id not in stop_to_idx:
        raise domain.StopNotFoundError(stop_id)
    idx_to_stop = list(stop_to_idx)
    mask = reachability(dist[stop_to_idx[stop_id]], minutes)
    return [idx_to_stop[j] for j in np.flatnonzero(mask)]
