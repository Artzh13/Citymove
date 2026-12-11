"""Публічні імпорти транспортного ядра CityMove."""

from ..domain import Network
from .allpairs import (
    AllPairsShortestPaths,
    FloydWarshall,
    RepeatedDijkstra,
    all_pairs_dijkstra,
    compare,
    compare_floyd_warshall_vs_dijkstra,
    dijkstra_matrix,
    floyd_warshall,
    floyd_warshall_matrix,
)
from .benchmark import run_benchmark
from .graph import Graph, TransportGraph, active_trips, build_graph
from .isochrones import LIMITS, coverage_all, coverage_from, distance_matrix, isochrone_stops, reachability
from .matrices import (
    adjacency_matrix,
    build_adjacency_matrix,
    build_travel_time_matrix,
    travel_time_matrix,
    walking_matrix,
)
from .metrics import (
    average_shortest_path_length,
    calculate_network_metrics,
    degree_centrality,
    get_network_topology,
    network_diameter,
)
from .routing import INF, Journey, Leg, State, TransportRouter, find_journey, shortest_path_from


def format_benchmark_report(network: Network | None = None) -> str:
    """Повертає консольний звіт першого демо за старим публічним імпортом."""
    from scripts.core_verification import format_benchmark_report as report

    return report(network)
