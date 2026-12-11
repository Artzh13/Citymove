"""Події та стан інтерфейсу."""

from ..core import Journey


class Observable:
    """Реалізує патерн Observer для сповіщення підписників про події."""

    def __init__(self):
        """Ініціалізує словник подій та їхніх підписників."""
        self._listeners = {}

    def subscribe(self, event: str, callback) -> None:
        """
        Підписує функцію на певну подію.

        event — назва події.
        callback — функція, яка викликається при виникненні події.
        """
        self._listeners.setdefault(event, []).append(callback)

    def notify(self, event: str, value) -> None:
        """
        Сповіщає всіх підписників про виникнення події.

        event — назва події.
        value — значення, яке передається підписникам.
        """
        for callback in self._listeners.get(event, []):
            callback(value)


class AppState(Observable):
    """Вибрані зупинки, час і результат пошуку незалежно від tkinter."""

    def __init__(self) -> None:
        super().__init__()
        self.origin: str | None = None
        self.destination: str | None = None
        self.journey: Journey | None = None
        self.time = 480.0

    def select(self, stop_id: str) -> None:
        """Чергує вибір початку, кінця та нового початку маршруту."""
        if self.origin is None or self.destination is not None or stop_id == self.origin:
            self.origin, self.destination = stop_id, None
            self.journey = None
        else:
            self.destination = stop_id
        self.notify("selection", stop_id)

    def clear(self) -> None:
        """Скидає вибрану пару зупинок і поточний маршрут."""
        self.origin = self.destination = None
        self.journey = None
        self.notify("selection", None)

    def set_journey(self, journey: Journey | None, error: str | None = None) -> None:
        """Зберігає результат пошуку й оновлює підписані віджети."""
        self.journey = journey
        self.notify("journey", (journey, error))
