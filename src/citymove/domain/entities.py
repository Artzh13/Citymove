"""Сутності транспортної мережі та іменовані кортежі."""
from typing import Iterable, Iterator, NamedTuple
from .errors import ScheduleError
from .transport import TransportUnit


class StopTime(NamedTuple):
    """Час прибуття та відправлення на зупинці у хвилинах."""
    stop_id: str
    arrival: int
    departure: int


class Edge(NamedTuple):
    """Ребро графа з часом відправлення та тривалістю руху."""
    to_stop: str
    departure: int
    travel: int
    trip_id: str


class Stop:
    """
    Представляє фізичну зупинку в транспортній мережі.
    Зупинки — сутності: дві зупинки рівні, якщо мають однаковий stop_id.

    Атрибути:
        stop_id (str): Унікальний ідентифікатор зупинки (лише для читання).
        name (str): Назва зупинки.
        lat (float): Географічна широта в градусах.
        lon (float): Географічна довгота в градусах.
    """

    def __init__(self, stop_id: str, name: str, lat: float, lon: float) -> None:
        self._stop_id = stop_id
        self.name = name
        self.lat = lat
        self.lon = lon

    @property
    def stop_id(self) -> str:
        """Повертає ідентифікатор зупинки."""
        return self._stop_id

    @property
    def name(self) -> str:
        """Повертає назву зупинки."""
        return self._name

    @name.setter
    def name(self, value: str) -> None:
        """
        Встановлює назву зупинки.

        Винятки:
            ValueError: Якщо передано порожній рядок.
        """
        if not value.strip():
            raise ValueError("Назва зупинки не може бути порожньою.")
        self._name = value

    @property
    def lat(self) -> float:
        """Повертає географічну широту зупинки."""
        return self._lat

    @lat.setter
    def lat(self, value: float) -> None:
        """
        Встановлює географічну широту.

        Винятки:
            ValueError: Якщо значення виходить за межі [-90.0; 90.0].
        """
        if not (-90.0 <= value <= 90.0):
            raise ValueError(f"Некоректна широта: {value}")
        self._lat = value

    @property
    def lon(self) -> float:
        """Повертає географічну довготу зупинки."""
        return self._lon

    @lon.setter
    def lon(self, value: float) -> None:
        """
        Встановлює географічну довготу.

        Винятки:
            ValueError: Якщо значення виходить за межі [-180.0; 180.0].
        """
        if not (-180.0 <= value <= 180.0):
            raise ValueError(f"Некоректна довгота: {value}")
        self._lon = value

    def __str__(self) -> str:
        """Повертає текстове представлення зупинки."""
        return f"Зупинка '{self.name}' ({self.stop_id})"

    def __repr__(self) -> str:
        """Повертає однозначне представлення, з якого можна відтворити об'єкт."""
        return f"Stop({self.stop_id!r}, {self.name!r}, {self.lat!r}, {self.lon!r})"

    def __eq__(self, other: object) -> bool:
        """Зупинки рівні, якщо мають однаковий stop_id (назва та координати не враховуються)."""
        if not isinstance(other, Stop):
            return NotImplemented
        return self.stop_id == other.stop_id

    def __hash__(self) -> int:
        """Хеш за незмінним stop_id, щоб Stop можна було класти в set і використовувати як ключ dict."""
        return hash(self.stop_id)


class Route:
    """
    Транспортний маршрут, який об'єднує транспортний засіб та послідовність зупинок.
    Маршрут є ітерованим: `for stop_id in route` обходить зупинки в порядку проходження.

    Атрибути:
        route_id (str): Унікальний технічний ідентифікатор маршруту.
        short_name (str): Короткий номер маршруту для виводу користувачу (наприклад, "1", "11").
        transport (TransportUnit): Об'єкт транспортного засобу, що обслуговує маршрут.
        stops (list[str]): Список ідентифікаторів зупинок маршруту у порядку проходження.
    """

    def __init__(self, route_id: str, short_name: str, transport: TransportUnit, stops: list[str]) -> None:
        self._route_id = route_id
        self._short_name = short_name
        self._transport = transport
        # копія, щоб зміна списку ззовні не змінювала маршрут непомітно
        self._stops = list(stops)

    @property
    def route_id(self) -> str:
        """Повертає технічний ідентифікатор маршруту."""
        return self._route_id

    @property
    def short_name(self) -> str:
        """Повертає короткий номер маршруту."""
        return self._short_name

    @property
    def transport(self) -> TransportUnit:
        """Повертає транспортний засіб маршруту."""
        return self._transport

    @property
    def stops(self) -> list[str]:
        """Повертає список ID зупинок маршруту."""
        return self._stops

    def __len__(self) -> int:
        """Повертає кількість зупинок маршруту."""
        return len(self._stops)

    def __iter__(self) -> Iterator[str]:
        """Послідовно обходить ID зупинок маршруту від першої до останньої."""
        return iter(self._stops)

    def __str__(self) -> str:
        """Повертає текстове представлення маршруту із зазначенням типу транспорту."""
        return f"Маршрут {self.short_name} [{self.transport.name()}]: {len(self.stops)} зупинок"

    def __repr__(self) -> str:
        return f"Route({self.route_id!r}, {self.short_name!r}, {self.transport!r}, {self.stops!r})"


class Passenger:
    """
    Пасажир, який користується транспортною мережею.

    Атрибути:
        passenger_id (str): Унікальний ідентифікатор пасажира.
        name (str): Ім'я пасажира.
    """

    def __init__(self, passenger_id: str, name: str = "Unknown") -> None:
        self._passenger_id = passenger_id
        self.name = name

    @property
    def passenger_id(self) -> str:
        """Повертає ідентифікатор пасажира."""
        return self._passenger_id

    @property
    def name(self) -> str:
        """Повертає ім'я пасажира."""
        return self._name

    @name.setter
    def name(self, value: str) -> None:
        """
        Встановлює ім'я пасажира. Якщо передано порожній рядок, встановлює 'Unknown'.
        """
        self._name = value if value.strip() else "Unknown"

    def __repr__(self) -> str:
        return f"Passenger({self.passenger_id!r}, {self.name!r})"


class Trip:
    """
    Конкретний рейс за певним маршрутом із детальним розкладом.

    Атрибути:
        trip_id (str): Унікальний ідентифікатор рейсу.
        route (Route): Об'єкт маршруту, за яким здійснюється рейс.
        start_time (int): Загальний час відправлення.
        service_id (str): Ідентифікатор днів курсування (будні/вихідні).
        direction_id (int): Напрямок рейсу за GTFS (0 або 1).
        stop_times (list[tuple[str, int, int]]): Розклад руху у форматі (stop_id, arrival_min, departure_min).
    """

    def __init__(self, trip_id: str, route: Route, start_time: int, service_id: str,
                 stop_times: Iterable[tuple[str, int, int]], direction_id: int = 0) -> None:
        self._trip_id = trip_id
        self._route = route
        self.start_time = start_time
        self._service_id = service_id
        self._stop_times = [StopTime(*st) for st in stop_times]
        self._direction_id = direction_id

    @property
    def trip_id(self) -> str:
        """Повертає ідентифікатор рейсу."""
        return self._trip_id

    @property
    def route(self) -> Route:
        """Повертає маршрут рейсу."""
        return self._route

    @property
    def service_id(self) -> str:
        """Повертає ідентифікатор днів курсування рейсу."""
        return self._service_id

    @property
    def stop_times(self) -> list[StopTime]:
        """Повертає розклад руху рейсу зупинками у хвилинах."""
        return self._stop_times

    @property
    def direction_id(self) -> int:
        """Повертає напрямок рейсу, для старих даних за замовчуванням 0."""
        return getattr(self, "_direction_id", 0)

    @property
    def start_time(self) -> int:
        """Повертає час відправлення рейсу."""
        return self._start_time

    @start_time.setter
    def start_time(self, value: int) -> None:
        """
        Встановлює час відправлення.

        Винятки:
            ValueError: Якщо час є від'ємним числом.
        """
        if value < 0:
            raise ValueError("Час відправлення не може бути від'ємним.")
        self._start_time = value

    def edges(self) -> Iterator[tuple[str, Edge]]:
        """Генерує ребра графа між сусідніми зупинками рейсу у форматі Network.edges."""
        for (from_stop, _, departure), (to_stop, arrival, _) in zip(self._stop_times, self._stop_times[1:]):
            yield from_stop, Edge(to_stop, departure, arrival - departure, self._trip_id)

    def validate_schedule(self) -> None:
        """
        Перевіряє, що час у розкладі не йде назад.

        Винятки:
            ScheduleError: Якщо відправлення раніше прибуття або наступна зупинка раніше попередньої.
        """
        last_time = 0
        for stop_id, arrival, departure in self._stop_times:
            if departure < arrival:
                raise ScheduleError(f"Рейс '{self.trip_id}': відправлення з '{stop_id}' раніше прибуття.")
            if arrival < last_time:
                raise ScheduleError(f"Рейс '{self.trip_id}': час на зупинці '{stop_id}' йде назад.")
            last_time = departure

    def __repr__(self) -> str:
        return (f"Trip({self.trip_id!r}, route={self.route.route_id!r}, start_time={self.start_time}, "
                f"service_id={self.service_id!r}, stops={len(self.stop_times)})")
