"""Публічний API доменної моделі CityMove."""
from .errors import (NetworkError, StopNotFoundError, RouteNotFoundError,
                     PathNotFoundError, DisconnectedNetworkError, ScheduleError, DuplicateEntityError)
from .transport import TransportUnit, Bus, Tram, Trolleybus, Metro, TransportFactory
from .entities import Stop, Route, Passenger, Trip, StopTime, Edge
from .schedule import Schedule, ServiceCalendar
from .network import Network
from .serialization import network_from_dict, network_to_dict
from .timeutil import gtfs_to_minutes, hhmm_to_minutes, minutes_to_hhmm

__all__ = [
    "NetworkError", "StopNotFoundError", "RouteNotFoundError", "DisconnectedNetworkError",
    "ScheduleError", "DuplicateEntityError",
    "Stop", "TransportUnit", "Bus", "Tram", "Trolleybus", "Metro", "TransportFactory",
    "Route", "Passenger", "Trip", "ServiceCalendar", "Network", "Schedule",
    "network_to_dict", "network_from_dict",
    "PathNotFoundError", "StopTime", "Edge",
    "gtfs_to_minutes", "hhmm_to_minutes", "minutes_to_hhmm",
]
