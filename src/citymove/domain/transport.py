"""Транспортні одиниці та спільна фабрика."""
from abc import ABC, abstractmethod
from typing import Any

class TransportUnit(ABC):
    """
    Абстрактний базовий клас для всіх видів транспорту.
    Усі характеристики є незмінними після створення.

    Атрибути:
        speed (float): Середня швидкість руху.
        capacity (int): Максимальна місткість пасажирів.
        fare (float): Вартість проїзду.
    """

    def __init__(self, speed: float, capacity: int, fare: float) -> None:
        self._speed = speed
        self._capacity = capacity
        self._fare = fare

    @property
    def speed(self) -> float:
        """Повертає середню швидкість транспорту."""
        return self._speed

    @property
    def capacity(self) -> int:
        """Повертає максимальну місткість транспорту."""
        return self._capacity

    @property
    def fare(self) -> float:
        """Повертає вартість проїзду."""
        return self._fare

    @abstractmethod
    def name(self) -> str:
        """Повертає назву виду транспорту, реалізується у класах-нащадках."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}()"

    def __deepcopy__(self, memo: dict[int, Any]) -> 'TransportUnit':
        """Транспортні одиниці незмінні, тому копіювання повертає той самий екземпляр (Flyweight)."""
        return self


class Bus(TransportUnit):
    """Клас автобуса із захардкодженими характеристиками (швидкість 20.0, місткість 80, тариф 15.0)."""
    kind = "bus"
    gtfs_type = "3"

    def __init__(self) -> None:
        super().__init__(speed=20.0, capacity=80, fare=15.0)

    def name(self) -> str:
        return "Автобус"


class Tram(TransportUnit):
    """Клас трамвая із захардкодженими характеристиками (швидкість 16.0, місткість 150, тариф 8.0)."""
    kind = "tram"
    gtfs_type = "0"

    def __init__(self) -> None:
        super().__init__(speed=16.0, capacity=150, fare=8.0)

    def name(self) -> str:
        return "Трамвай"


class Trolleybus(TransportUnit):
    """Клас тролейбуса із захардкодженими характеристиками (швидкість 18.0, місткість 100, тариф 12.0)."""
    kind = "trolleybus"
    gtfs_type = "11"

    def __init__(self) -> None:
        super().__init__(speed=18.0, capacity=100, fare=12.0)

    def name(self) -> str:
        return "Тролейбус"


class Metro(TransportUnit):
    """Клас метро із захардкодженими характеристиками (швидкість 40.0, місткість 1000, тариф 20.0)."""
    kind = "metro"
    gtfs_type = "1"

    def __init__(self) -> None:
        super().__init__(speed=40.0, capacity=1000, fare=20.0)

    def name(self) -> str:
        return "Метро"


class TransportFactory:
    """Фабрика транспортних одиниць (Factory Method + Flyweight) для уникнення дублікатів."""

    KINDS: dict[str, type[TransportUnit]] = {
        "bus": Bus,
        "tram": Tram,
        "trolleybus": Trolleybus,
        "metro": Metro,
    }
    GTFS: dict[str, str] = {
        "0": "tram",
        "1": "metro",
        "3": "bus",
        "11": "trolleybus",
    }
    _pool: dict[str, TransportUnit] = {}

    @classmethod
    def get(cls, kind: str) -> TransportUnit:
        """Повертає спільний незмінний екземпляр транспорту за назвою виду."""
        if kind not in cls.KINDS:
            raise ValueError(f"Невідомий вид транспорту: {kind}")
        if kind not in cls._pool:
            cls._pool[kind] = cls.KINDS[kind]()
        return cls._pool[kind]

    @classmethod
    def from_gtfs(cls, route_type: str) -> TransportUnit:
        """Повертає транспортний засіб за GTFS-кодом route_type (невідомі -> bus)."""
        return cls.get(cls.GTFS.get(route_type, "bus"))
