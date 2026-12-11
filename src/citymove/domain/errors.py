"""Винятки транспортної мережі."""

class NetworkError(Exception):
    """Базовий клас для всіх помилок транспортної мережі."""


class StopNotFoundError(NetworkError):
    """Виняток, що викидається, якщо зупинку не знайдено в мережі."""
    def __init__(self, stop_id: str) -> None:
        super().__init__(f"Зупинку з ID {stop_id} не знайдено!")
        self.stop_id = stop_id


class RouteNotFoundError(NetworkError):
    """Маршрут із заданим ID відсутній."""
    def __init__(self, route_id: str) -> None:
        self.route_id = route_id
        super().__init__(f"Маршрут з ID {route_id} не знайдено!")


class PathNotFoundError(RouteNotFoundError):
    """Між заданими зупинками немає шляху."""
    def __init__(self, from_stop: str, to_stop: str) -> None:
        self.from_stop = from_stop
        self.to_stop = to_stop
        NetworkError.__init__(self, f"Не вдалося знайти маршрут від {from_stop} до {to_stop}!")


class DisconnectedNetworkError(NetworkError):
    """Виняток, що викидається, якщо видалення вузла призведе до розриву мережі."""
    def __init__(self, message: str = "Операція призводить до розриву звʼязності транспортної системи!") -> None:
        super().__init__(message)


class ScheduleError(NetworkError):
    """Виняток, що викидається при помилках у розкладі (наприклад, некоректний час)."""
    def __init__(self, message: str = "Виявлено помилку у часі або розкладі рейсів!") -> None:
        super().__init__(message)


class DuplicateEntityError(NetworkError, ValueError):
    """
    Виняток, що викидається при спробі додати в мережу об'єкт з уже наявним ID.
    Успадковується також від ValueError, щоб не ламати код, який перехоплює ValueError.
    """
    def __init__(self, entity: str, entity_id: str) -> None:
        super().__init__(f"{entity} з ID '{entity_id}' вже існує в мережі.")
        self.entity = entity
        self.entity_id = entity_id
