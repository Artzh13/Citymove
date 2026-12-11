"""
Модуль графічного інтерфейсу (GUI) на основі бібліотеки tkinter.

Забезпечує інтерактивне полотно для візуалізації міської транспортної мережі,
масштабування, панорамування, фільтрацію за видами транспорту, побудову маршруту
кліком по парі зупинок і анімацію руху транспорту за розкладом.

Запуск однією командою з кореня репозиторію:
    python -m src.citymove.ui                      # фід із config.json
    python -m src.citymove.ui --feed data/gtfs_kyiv.zip
    python -m src.citymove.cli gui                 # те саме через CLI
"""

import argparse
import math
import sys
import tkinter as tk
from tkinter import ttk
from typing import Any

from .core import Journey, TransportRouter
from .domain import Network, NetworkError, Route, ScheduleError, Stop, Trip, hhmm_to_minutes
from .infra import Settings, logger, memoize, setup_logging

# Палітра кольорів та стилів транспорту (сучасна, контрастна)
TRANSPORT_STYLES: dict[str, dict[str, Any]] = {
    "Метро": {"color": "#e11d48", "width": 4.5, "z": 4},
    "Трамвай": {"color": "#ea580c", "width": 3.0, "z": 3},
    "Тролейбус": {"color": "#059669", "width": 2.2, "z": 2},
    "Автобус": {"color": "#2563eb", "width": 1.6, "z": 1},
}
DEFAULT_STYLE: dict[str, Any] = {"color": "#64748b", "width": 1.5, "z": 0}

CANVAS_BG: str = "#f8fafc"
STOP_OUTLINE: str = "#0f172a"
STOP_FILL: str = "#ffffff"
STOP_HUB_FILL: str = "#fef08a"
HIGHLIGHT_COLOR: str = "#d97706"
HIGHLIGHT_ROUTE_COLOR: str = "#dc2626"
JOURNEY_COLOR: str = "#7c3aed"
ORIGIN_COLOR: str = "#16a34a"
LABEL_COLOR: str = "#0f172a"

# Назви видів транспорту в множині для бічної панелі («Трамвай» -> «Трамваї»)
TRANSPORT_PLURALS: dict[str, str] = {
    "Метро": "Метро",
    "Трамвай": "Трамваї",
    "Тролейбус": "Тролейбуси",
    "Автобус": "Автобуси",
}
WEEKDAY_NAMES: tuple[str, ...] = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд")
HINT_TEXT = ("💡 Клікніть на зупинку для перегляду маршрутів або оберіть пару зупинок "
             "(звідки -> куди) для пошуку шляху.")


def transport_name(route: Route) -> str:
    """Назва виду транспорту маршруту («Автобус», «Трамвай»…) або порожній рядок."""
    return route.transport.name() if hasattr(route.transport, "name") else ""


def compute_trip_position(
    trip: Trip,
    sim_time: float,
    stops: dict[str, Stop],
) -> tuple[float, float] | None:
    """
    Обчислює географічні координати (lon, lat) транспортної одиниці на рейсі
    у момент часу sim_time за допомогою лінійної інтерполяції між зупинками.

    :param trip: об'єкт рейсу з розкладом stop_times.
    :param sim_time: поточний час симуляції у хвилинах від опівночі.
    :param stops: словник зупинок мережі {stop_id: Stop}.
    :return: кортеж (lon, lat) або None, якщо рейс неактивний чи має < 2 зупинок.
    """
    schedule = trip.stop_times
    if len(schedule) < 2:
        return None

    start_dep = schedule[0][2]
    end_arr = schedule[-1][1]
    if sim_time < start_dep or sim_time > end_arr:
        return None

    for idx, (stop_id, arr_min, dep_min) in enumerate(schedule):
        if arr_min <= sim_time <= dep_min:
            stop = stops.get(stop_id)
            return (stop.lon, stop.lat) if stop else None

        if idx < len(schedule) - 1:
            next_id, next_arr, _ = schedule[idx + 1]
            if dep_min <= sim_time <= next_arr:
                s1 = stops.get(stop_id)
                s2 = stops.get(next_id)
                if not s1 or not s2:
                    return None
                span = next_arr - dep_min
                if span <= 0:
                    return (s2.lon, s2.lat)
                ratio = (sim_time - dep_min) / span
                lon = s1.lon + (s2.lon - s1.lon) * ratio
                lat = s1.lat + (s2.lat - s1.lat) * ratio
                return (lon, lat)

    return None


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


class Paused:
    """Стан призупиненої симуляції, у якому час не змінюється."""

    label = "▶ Пуск"

    def toggle(self, clock) -> None:
        """Переводить годинник симуляції у стан відтворення."""
        clock.state = Playing()

    def tick(self, clock, dt: float) -> None:
        """Залишає час симуляції незмінним під час паузи."""
        pass


class Playing:
    """Стан активної симуляції, у якому час поступово збільшується."""

    label = "⏸ Пауза"

    def toggle(self, clock) -> None:
        """Переводить годинник симуляції у стан паузи."""
        clock.state = Paused()

    def tick(self, clock, dt: float) -> None:
        """
        Збільшує час симуляції з урахуванням швидкості.

        clock — годинник симуляції.
        dt — тривалість одного кроку в секундах.
        """
        clock.set_time(clock.time + clock.speed * dt)


class SimulationClock(Observable):
    """
    Керує часом, швидкістю та станом симуляції руху транспорту.

    Використовує патерн State для перемикання між відтворенням
    і паузою та Observer для сповіщення підписників.
    """

    def __init__(self, root, start: float = 480,
                 speed: float = 1.0,
                 period_ms: int = 100,
                 weekday: int = 0):
        """
        Ініціалізує годинник симуляції.

        root — об'єкт Tkinter для планування оновлень.
        start — початковий час у хвилинах від початку доби.
        speed — хвилини симуляції за одну реальну секунду.
        period_ms — інтервал оновлення в мілісекундах.
        weekday — день тижня (0 — понеділок, 6 — неділя).
        """
        super().__init__()

        self.root = root
        self.time = start
        self.period = period_ms
        self.weekday = weekday
        self.state = Paused()
        self.job = None

        self.set_speed(speed)

    def set_time(self, time: float) -> None:
        """
        Встановлює поточний час симуляції.

        При переході через північ змінює день тижня.
        Сповіщає підписників про оновлення часу.
        """
        days, self.time = divmod(float(time), 1440)
        self.weekday = (self.weekday + int(days)) % 7

        self.notify("tick", self.time)

    def set_speed(self, speed: float) -> None:
        """
        Встановлює швидкість симуляції.

        Викликає ValueError, якщо швидкість недодатна
        або нескінченна.
        """
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError("Некоректна швидкість")

        self.speed = float(speed)

    def toggle(self) -> None:
        """
        Перемикає симуляцію між відтворенням і паузою.

        Запускає або скасовує таймер та сповіщає
        підписників про зміну стану.
        """
        self.state.toggle(self)

        if isinstance(self.state, Playing):
            self.job = self.root.after(
                self.period, self._loop
            )

        elif self.job is not None:
            self.root.after_cancel(self.job)
            self.job = None

        self.notify("state", self.state)

    def _loop(self) -> None:
        """
        Виконує один крок симуляції.

        Оновлює час відповідно до поточного стану
        та планує наступний крок через after().
        """
        self.job = None

        self.state.tick(self, self.period / 1000)

        if isinstance(self.state, Playing) and self.job is None:
            self.job = self.root.after(
                self.period, self._loop
            )

def positions_at(service: Network, time: float, weekday: int):
    """
    Визначає координати активних рейсів у заданий момент часу.

    Враховує рейси поточного дня та нічні рейси,
    які розпочалися попереднього дня.

    :param service: транспортна мережа.
    :param time: час у хвилинах від початку доби.
    :param weekday: день тижня (0 — понеділок, 6 — неділя).
    :return: генератор пар (рейс, координати).
    """
    for trip in service.trips.values():
        position = None

        # Перевіряємо рейси поточного дня
        if service.calendar.is_active(trip.service_id, weekday):
            position = compute_trip_position(
                trip, time, service.stops
            )

        # Перевіряємо нічні рейси попереднього дня
        if position is None:
            previous_day = (weekday - 1) % 7

            if service.calendar.is_active(trip.service_id, previous_day):
                position = compute_trip_position(
                    trip, time + 1440, service.stops
                )

        if position is not None:
            yield trip, position

class VehiclesLayer:
    """
    Керує графічним шаром транспортних засобів на карті.

    Створює, переміщує та видаляє маркери транспорту
    відповідно до поточного стану симуляції.
    """

    def __init__(self, canvas: tk.Canvas):
        """
        Ініціалізує шар транспортних засобів.

        canvas — полотно для відображення маркерів.
        items — словник ідентифікаторів рейсів та маркерів.
        """
        self.canvas = canvas
        self.items = {}

    def clear(self) -> None:
        """Видаляє всі маркери транспорту та очищає словник."""
        self.canvas.delete("vehicle")
        self.items.clear()

    def update(self, markers) -> None:
        """
        Оновлює розташування транспортних засобів на карті.

        markers — послідовність кортежів
        (trip_id, x, y, r, color), де:

        trip_id — ідентифікатор рейсу;
        x, y — координати центра маркера;
        r — половина розміру маркера;
        color — колір маркера.

        Наявні маркери переміщує через coords(),
        нові створює, а неактивні видаляє.
        """
        active = set()

        for trip_id, x, y, r, color in markers:
            active.add(trip_id)
            bounds = (x-r, y-r, x+r, y+r)

            # Переміщення наявного маркера
            if trip_id in self.items:
                self.canvas.coords(
                    self.items[trip_id], *bounds
                )

            # Створення маркера нового рейсу
            else:
                self.items[trip_id] = self.canvas.create_rectangle(
                    *bounds,
                    fill=color,
                    outline="#ffffff",
                    width=1.8,
                    tags=("vehicle", f"vehicle_{trip_id}")
                )

        # Видалення маркерів неактивних рейсів
        for trip_id in self.items.keys() - active:
            self.canvas.delete(self.items.pop(trip_id))

class NetworkCanvas(tk.Canvas):
    """
    Інтерактивне полотно Tkinter для візуалізації транспортної мережі.

    Підтримує:
      - географічну проекцію з урахуванням кривини широти (справжні пропорції);
      - чіткі маркери станцій (великі контрастні кола) та виділення пересадкових вузлів;
      - багаторівневе відмальовування з фільтрацією видів транспорту;
      - плавне масштабування (zoom in/out);
      - панорамування (перетягування мишею);
      - швидке фокусування на центрі міста;
      - інтерактивне підсвічування зупинок та їхніх маршрутів при кліку й наведенні;
      - дедуплікацію та чітке відображення підписів зупинок.
    """

    def __init__(
        self,
        master: Any = None,
        network: Network | None = None,
        width: int = 850,
        height: int = 650,
        bg: str = CANVAS_BG,
        *,
        max_walk_m: float = 0,
        walk_kmh: float = 4.5,
        transfer_penalty: float = 5.0,
        **kwargs: Any,
    ) -> None:
        """
        Ініціалізує полотно візуалізації мережі.

        :param master: батьківський віджет tkinter.
        :param network: об'єкт транспортної мережі для відображення.
        :param width: початкова ширина полотна в пікселях.
        :param height: початкова висота полотна в пікселях.
        :param bg: колір тла полотна.
        :param max_walk_m: найбільша відстань пішохідного переходу (0 — без переходів).
        :param walk_kmh: швидкість ходьби, км/год.
        :param transfer_penalty: штраф за пересадку у хвилинах.
        """
        super().__init__(master, width=width, height=height, bg=bg, **kwargs)
        self.width = width
        self.height = height
        self.network: Network | None = network
        self._router: TransportRouter | None = None
        self._max_walk_m = max_walk_m
        self._walk_kmh = walk_kmh
        self._cached_journey = None  # memoize-обгортка над пошуком; створюється в _reset_router()

        self.padding: float = 35.0
        self.scale: float = 1.0
        self.offset_x: float = 0.0
        self.offset_y: float = 0.0
        self.show_labels: bool = True
        self.base_stop_radius: float = 4.5

        # Фільтр увімкнених видів транспорту
        self.enabled_transports: set[str] = {"Метро", "Трамвай", "Тролейбус", "Автобус"}

        # Вибрана та підсвічена зупинка, пара для побудови маршруту
        self.selected_stop_id: str | None = None
        self.hovered_stop_id: str | None = None
        self.origin_stop_id: str | None = None
        self.destination_stop_id: str | None = None
        self.current_journey: Journey | None = None
        self.route_error: str | None = None
        self.departure_time: float = 480.0
        self.transfer_penalty: float = float(transfer_penalty)
        self.on_stop_select: Any = None
        self.on_stop_hover: Any = None
        self.on_journey_change: Any = None

        # Кеш маршрутів для кожної зупинки: {stop_id: [Route, ...]}
        self.stop_routes: dict[str, list[Route]] = {}
        # Кеш унікальних послідовностей зупинок маршрутів
        self.route_patterns: dict[str, set[tuple[str, ...]]] = {}

        # Географічні межі мережі та коефіцієнт корекції широти
        self.min_lon: float = 0.0
        self.max_lon: float = 0.0
        self.min_lat: float = 0.0
        self.max_lat: float = 0.0
        self._cos_lat: float = 1.0
        self._base_scale: float = 1.0
        self._base_offset_x: float = 0.0
        self._base_offset_y: float = 0.0

        # Координати для перетягування мишею
        self._drag_start_x: float = 0.0
        self._drag_start_y: float = 0.0
        self._dragged: bool = False

        # Годинник симуляції руху транспорту
        self.clock = SimulationClock(self)

        # Графічний шар рухомих транспортних засобів
        self.vehicles_layer = VehiclesLayer(self)

        # Підписка полотна на оновлення часу симуляції
        self.clock.subscribe("tick", self._on_clock_tick)



        self._bind_events()

        if self.network is not None:
            self.set_network(self.network)

    def _bind_events(self) -> None:
        """Підключає обробники подій миші для панорамування, вибору та масштабування."""
        self.bind("<ButtonPress-1>", self._on_mouse_down)
        self.bind("<B1-Motion>", self._on_drag_motion)
        self.bind("<ButtonRelease-1>", self._on_mouse_up)
        self.bind("<Motion>", self._on_mouse_move)
        self.bind("<MouseWheel>", self._on_mouse_wheel)
        self.bind("<Button-4>", lambda e: self.zoom(1.15, e.x, e.y))
        self.bind("<Button-5>", lambda e: self.zoom(1.0 / 1.15, e.x, e.y))
        self.bind("<Configure>", self._on_resize)

    def set_network(self, network: Network) -> None:
        """
        Встановлює нову мережу для відображення та центрує полотно.

        :param network: об'єкт Network.
        """
        self.network = network
        self._reset_router()
        self.selected_stop_id = None
        self.hovered_stop_id = None
        self.origin_stop_id = None
        self.destination_stop_id = None
        self.current_journey = None
        self.route_error = None

        # Будуємо мапінг зупинок до маршрутів (з урахуванням усіх рейсів)
        self.stop_routes.clear()
        if self.network:
            seen: dict[str, set[str]] = {}
            for route in self.network.routes.values():
                for sid in route.stops:
                    if route.route_id not in seen.setdefault(sid, set()):
                        seen[sid].add(route.route_id)
                        self.stop_routes.setdefault(sid, []).append(route)
            for trip in self.network.trips.values():
                for sid, _, _ in trip.stop_times:
                    if trip.route.route_id not in seen.setdefault(sid, set()):
                        seen[sid].add(trip.route.route_id)
                        self.stop_routes.setdefault(sid, []).append(trip.route)

        # Формуємо кеш послідовностей зупинок маршрутів
        self.route_patterns.clear()

        for trip in network.trips.values():
            stops = tuple(
                stop_time[0]
                for stop_time in trip.stop_times
            )

            if len(stops) >= 2:
                self.route_patterns.setdefault(
                    trip.route.route_id, set()
                ).add(stops)
        # Для великих мереж підписи за замовчуванням вимкнені, щоб уникнути захаращення
        if network and len(network.stops) > 50:
            self.show_labels = False

        self._compute_bounds()
        self.reset_view()

    def _reset_router(self) -> None:
        """
        Створює роутер для поточної мережі та новий кеш знайдених шляхів.

        Роутер будує граф один раз; повторні запити з тими самими аргументами
        (зупинки, час, штраф) повертаються з кешу ``@memoize``, поки граф актуальний.
        """
        self._router = None
        self._cached_journey = None
        if self.network is None:
            return
        self._router = TransportRouter(self.network, max_walk_m=self._max_walk_m,
                                       walk_kmh=self._walk_kmh, weekday=self.weekday)
        router = self._router

        @memoize(maxsize=512)
        def search(origin_id: str, dest_id: str, time_0: float, penalty: float) -> Journey:
            return router.journey(origin_id, dest_id, time_0, penalty)

        self._cached_journey = search

    def clear_route_cache(self) -> None:
        """Очищає кеш шляхів і перебудовує граф після ручної зміни мережі."""
        if self._router is not None:
            self._router.refresh_graph()
        if self._cached_journey is not None:
            self._cached_journey.cache_clear()

    @property
    def weekday(self) -> int:
        """День тижня симуляції й пошуку маршруту (0 — понеділок, 6 — неділя)."""
        return self.clock.weekday

    def set_weekday(self, weekday: int) -> None:
        """
        Задає день тижня: рух транспорту й пошук шляху враховують лише рейси цього дня.

        Якщо вибрано пару зупинок, шлях перебудовується для нового дня.

        :raises ValueError: якщо weekday не в діапазоні 0..6.
        """
        if isinstance(weekday, bool) or not isinstance(weekday, int) or not 0 <= weekday <= 6:
            raise ValueError(f"День тижня має бути цілим від 0 до 6, отримано: {weekday!r}")
        self.clock.weekday = weekday
        self.draw_vehicles()
        if self.origin_stop_id and self.destination_stop_id:
            self.find_route(self.origin_stop_id, self.destination_stop_id)

    def _compute_bounds(self) -> None:
        """Обчислює крайні координати (bounding box) для зупинок мережі."""
        if not self.network or not self.network.stops:
            self.min_lon = self.max_lon = self.min_lat = self.max_lat = 0.0
            self._cos_lat = 1.0
            return

        lons = [stop.lon for stop in self.network.stops.values()]
        lats = [stop.lat for stop in self.network.stops.values()]
        self.min_lon, self.max_lon = min(lons), max(lons)
        self.min_lat, self.max_lat = min(lats), max(lats)

        mid_lat = (self.min_lat + self.max_lat) / 2.0
        self._cos_lat = max(math.cos(math.radians(mid_lat)), 0.01)

    def reset_view(self) -> None:
        """Скидає масштаб і зсув так, щоб уся мережа повністю вміщувалася на полотні."""
        self.scale = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0

        cur_w = float(self.winfo_width()) if self.winfo_width() > 1 else float(self.width)
        cur_h = float(self.winfo_height()) if self.winfo_height() > 1 else float(self.height)

        if abs(self.max_lon - self.min_lon) < 1e-9 and abs(self.max_lat - self.min_lat) < 1e-9:
            self._base_scale = 1.0
            self._base_offset_x = cur_w / 2.0
            self._base_offset_y = cur_h / 2.0
        else:
            span_x = max((self.max_lon - self.min_lon) * self._cos_lat, 1e-6)
            span_y = max(self.max_lat - self.min_lat, 1e-6)

            avail_w = max(cur_w - 2.0 * self.padding, 10.0)
            avail_h = max(cur_h - 2.0 * self.padding, 10.0)

            self._base_scale = min(avail_w / span_x, avail_h / span_y)
            self._base_offset_x = self.padding + (avail_w - span_x * self._base_scale) / 2.0
            self._base_offset_y = self.padding + (avail_h - span_y * self._base_scale) / 2.0

        self.draw_network()

    def focus_center(self) -> None:
        """
        Фокусує вигляд на центральній частині міста зі зручним збільшенням.
        Виключає далекі заміські зупинки, депонує фокус на ядрі міської активності.
        """
        if not self.network or not self.network.stops:
            return

        # Шукаємо зупинки ядра Києва (між 50.38 і 50.52 широти, 30.38 і 30.65 довготи)
        core_stops = [
            s for s in self.network.stops.values()
            if 50.36 <= s.lat <= 50.53 and 30.36 <= s.lon <= 30.66
        ]
        if not core_stops:
            core_stops = list(self.network.stops.values())

        lons = [s.lon for s in core_stops]
        lats = [s.lat for s in core_stops]
        center_lon = sum(lons) / len(lons)
        center_lat = sum(lats) / len(lats)

        # Скидаємо базовий огляд і масштабуємо у 2.4 рази до центру міста
        self.reset_view()
        cur_w = float(self.winfo_width()) if self.winfo_width() > 1 else float(self.width)
        cur_h = float(self.winfo_height()) if self.winfo_height() > 1 else float(self.height)

        target_x, target_y = self.geo_to_canvas(center_lon, center_lat)
        self.offset_x += cur_w / 2.0 - target_x
        self.offset_y += cur_h / 2.0 - target_y
        self.zoom(2.3, cur_w / 2.0, cur_h / 2.0)

    def set_transport_filter(self, enabled_types: set[str]) -> None:
        """
        Встановлює набір увімкнених видів транспорту та оновлює полотно.

        :param enabled_types: множина назв транспорту, наприклад {"Трамвай", "Тролейбус"}.
        """
        self.enabled_transports = set(enabled_types)
        self.draw_network()

    def geo_to_canvas(self, lon: float, lat: float) -> tuple[float, float]:
        """
        Перетворює географічні координати (lon, lat) у координати полотна (x, y).

        :param lon: географічна довгота.
        :param lat: географічна широта.
        :return: пара екранних координат (x, y).
        """
        cur_w = float(self.winfo_width()) if self.winfo_width() > 1 else float(self.width)
        cur_h = float(self.winfo_height()) if self.winfo_height() > 1 else float(self.height)

        base_x = (lon - self.min_lon) * self._cos_lat * self._base_scale + self._base_offset_x
        # Інвертуємо вісь Y: північ (вища широта) має бути вгорі полотна
        base_y = cur_h - ((lat - self.min_lat) * self._base_scale + self._base_offset_y)

        cx, cy = cur_w / 2.0, cur_h / 2.0
        x = (base_x - cx) * self.scale + cx + self.offset_x
        y = (base_y - cy) * self.scale + cy + self.offset_y
        return x, y

    def canvas_to_geo(self, x: float, y: float) -> tuple[float, float]:
        """
        Зворотне перетворення координат полотна (x, y) у географічні координати.

        :param x: координата x на полотні.
        :param y: координата y на полотні.
        :return: пара (lon, lat).
        """
        cur_w = float(self.winfo_width()) if self.winfo_width() > 1 else float(self.width)
        cur_h = float(self.winfo_height()) if self.winfo_height() > 1 else float(self.height)

        cx, cy = cur_w / 2.0, cur_h / 2.0
        base_x = (x - cx - self.offset_x) / self.scale + cx
        base_y = (y - cy - self.offset_y) / self.scale + cy

        lon = (base_x - self._base_offset_x) / (self._base_scale * self._cos_lat) + self.min_lon
        lat = (cur_h - base_y - self._base_offset_y) / self._base_scale + self.min_lat
        return lon, lat

    def _get_route_patterns(self, route: Route) -> set[tuple[str, ...]]:
        """
        Повертає унікальні послідовності зупинок маршруту з кешу.

        Якщо маршрут не має придатних рейсів, використовує
        його основний список зупинок.

        :param route: транспортний маршрут.
        :return: множина унікальних послідовностей зупинок.
        """
        return self.route_patterns.get(
            route.route_id, {tuple(route.stops)}
        )

    def draw_network(self) -> None:
        """Повністю перемальовує лінії маршрутів, вузли зупинок та підписи."""
        self.vehicles_layer.clear()
        self.delete("all")
        if not self.network or not self.network.stops:
            self.create_text(
                self.width / 2.0,
                self.height / 2.0,
                text="Мережа порожня або не завантажена",
                font=("TkDefaultFont", 12),
                fill="#64748b",
                tags="empty_msg",
            )
            return

        # Визначаємо маршрути, пов'язані з вибраною зупинкою (для підсвічування)
        active_route_ids: set[str] = set()
        if self.selected_stop_id and self.selected_stop_id in self.stop_routes:
            active_route_ids = {r.route_id for r in self.stop_routes[self.selected_stop_id]}

        # 1. Сортуємо маршрути за пріоритетом шарів (Автобуси знизу, Трамваї та Метро зверху)
        sorted_routes = sorted(
            self.network.routes.values(),
            key=lambda r: TRANSPORT_STYLES.get(transport_name(r), DEFAULT_STYLE)["z"],
        )

        # 2. Малюємо лінії маршрутів з урахуванням усіх варіантів рейсів
        for route in sorted_routes:
            kind = transport_name(route)

            if kind and kind not in self.enabled_transports:
                continue

            style = TRANSPORT_STYLES.get(kind, DEFAULT_STYLE)
            is_active = route.route_id in active_route_ids

            line_color = HIGHLIGHT_ROUTE_COLOR if is_active else style["color"]
            line_width = style["width"] + 2.0 if is_active else style["width"]

            # Отримуємо унікальні послідовності зупинок маршруту
            for pattern in self._get_route_patterns(route):
                coords: list[float] = []

                # Перетворюємо координати зупинок на координати полотна
                for stop_id in pattern:
                    stop = self.network.stops.get(stop_id)

                    if stop:
                        coords.extend(
                            self.geo_to_canvas(stop.lon, stop.lat)
                        )

                # Малюємо окрему лінію для кожного варіанта маршруту
                if len(coords) >= 4:
                    self.create_line(
                        coords,
                        fill=line_color,
                        width=line_width,
                        capstyle=tk.ROUND,
                        joinstyle=tk.ROUND,
                        tags=("route", f"route_{route.route_id}"),
                    )
        # 2.1. Підсвічуємо знайдений найкоротший шлях (якщо вибрана пара зупинок)
        if self.current_journey:
            for leg_idx, leg in enumerate(self.current_journey.legs):
                trip_id, frm_id, to_id, _dep, _arr = leg
                leg_coords = self._extract_leg_coords(trip_id, frm_id, to_id)
                if len(leg_coords) >= 4:
                    self.create_line(
                        leg_coords,
                        fill=JOURNEY_COLOR,
                        width=5.5,
                        capstyle=tk.ROUND,
                        joinstyle=tk.ROUND,
                        dash=(6, 4) if trip_id is None else (),
                        tags=("journey", "journey_leg", f"journey_leg_{leg_idx}"),
                    )

        # 3. Динамічний розмір зупинки (зростає при наближенні)
        current_radius = max(3.5, min(8.5, self.base_stop_radius * math.sqrt(self.scale)))

        # 4. Малюємо зупинки (лише для активних видів транспорту; зупинки без маршрутів не ховаємо)
        visible_stops = [
            (sid, stop)
            for sid, stop in self.network.stops.items()
            if not self.stop_routes.get(sid)
            or any(
                transport_name(r) in self.enabled_transports
                for r in self.stop_routes[sid]
            )
        ]
        for stop_id, stop in visible_stops:
            x, y = self.geo_to_canvas(stop.lon, stop.lat)
            r = current_radius

            # Перевіряємо, чи це пересадковий вузол (кілька маршрутів)
            routes_count = len(self.stop_routes.get(stop_id, []))
            is_hub = routes_count >= 2
            is_origin = stop_id == self.origin_stop_id
            is_dest = stop_id == self.destination_stop_id
            is_selected = stop_id == self.selected_stop_id
            is_hovered = stop_id == self.hovered_stop_id

            if is_origin:
                r += 3.5
                fill_col = ORIGIN_COLOR
                out_col = "#14532d"
                out_w = 2.5
            elif is_dest:
                r += 3.5
                fill_col = JOURNEY_COLOR
                out_col = "#4c1d95"
                out_w = 2.5
            elif is_selected:
                r += 3.0
                fill_col = HIGHLIGHT_COLOR
                out_col = "#7c2d12"
                out_w = 2.5
            elif is_hovered:
                r += 2.0
                fill_col = "#38bdf8"
                out_col = "#0369a1"
                out_w = 2.0
            elif is_hub:
                r += 1.0
                fill_col = STOP_HUB_FILL
                out_col = STOP_OUTLINE
                out_w = 1.5
            else:
                fill_col = STOP_FILL
                out_col = STOP_OUTLINE
                out_w = 1.2

            self.create_oval(
                x - r,
                y - r,
                x + r,
                y + r,
                fill=fill_col,
                outline=out_col,
                width=out_w,
                tags=("stop", f"stop_{stop_id}"),
            )

        # 5. Підписи зупинок (з дедуплікацією за назвою для усунення перекриття)
        label_state = tk.NORMAL if self.show_labels else tk.HIDDEN
        drawn_names: set[str] = set()

        for stop_id, stop in visible_stops:
            x, y = self.geo_to_canvas(stop.lon, stop.lat)
            r = current_radius

            # Якщо підписи увімкнено, малюємо лише один підпис для зупинок з однаковою назвою
            if self.show_labels:
                if stop.name in drawn_names:
                    # Створюємо прихований підпис для збереження тегів тестування
                    self.create_text(
                        x, y, text=stop.name, state=tk.HIDDEN,
                        tags=("stop_label", f"label_{stop_id}")
                    )
                    continue
                drawn_names.add(stop.name)

            # Тіньова підкладка для високої читабельності
            if self.show_labels:
                self.create_text(
                    x + r + 5,
                    y + 1,
                    text=stop.name,
                    anchor=tk.W,
                    font=("TkDefaultFont", 8, "bold"),
                    fill="#ffffff",
                    state=label_state,
                    tags="label_shadow",
                )

            self.create_text(
                x + r + 4,
                y,
                text=stop.name,
                anchor=tk.W,
                font=("TkDefaultFont", 8),
                fill=LABEL_COLOR,
                state=label_state,
                tags=("stop_label", f"label_{stop_id}"),
            )

        # 6. Малюємо рухомі транспортні одиниці поверх карти
        self.draw_vehicles()

    def draw_vehicles(self) -> None:
        """
        Оновлює графічний шар рухомих транспортних засобів.

        Визначає активні рейси відповідно до поточного часу
        та дня тижня, враховує фільтри видів транспорту
        і перетворює географічні координати на екранні.

        Передає отримані маркери до VehiclesLayer.
        """
        if not self.network or not self.network.stops:
            self.vehicles_layer.clear()
            return

        # Розмір маркера залежно від масштабу карти
        r = max(
            4.5,
            min(9.0, self.base_stop_radius * math.sqrt(self.scale) + 1.0)
        )

        markers: list[tuple[str, float, float, float, str]] = []

        # Отримуємо активні рейси та їхні координати
        for trip, pos in positions_at(
            self.network, self.clock.time, self.clock.weekday
        ):
            t_name = (
                trip.route.transport.name()
                if hasattr(trip.route.transport, "name")
                else ""
            )

            # Враховуємо фільтри видів транспорту
            if t_name and t_name not in self.enabled_transports:
                continue

            # Перетворюємо географічні координати на екранні
            x, y = self.geo_to_canvas(pos[0], pos[1])

            color = TRANSPORT_STYLES.get(
                t_name, DEFAULT_STYLE
            )["color"]

            markers.append((trip.trip_id, x, y, r, color))

        # Оновлюємо графічний шар транспорту
        self.vehicles_layer.update(markers)

    @property
    def sim_time(self) -> float:
        """Повертає поточний час симуляції у хвилинах."""
        return self.clock.time

    @property
    def animation_speed(self) -> float:
        """Повертає поточну швидкість симуляції у хвилинах за секунду."""
        return self.clock.speed

    @property
    def animation_running(self) -> bool:
        """Повертає True, якщо симуляція перебуває у стані Playing."""
        return isinstance(self.clock.state, Playing)

    @property
    def _animation_job(self) -> str | None:
        """Повертає ідентифікатор запланованого таймера симуляції."""
        return self.clock.job

    def _on_clock_tick(self, sim_time: float) -> None:
        """
        Обробляє подію оновлення часу симуляції.

        :param sim_time: поточний час симуляції у хвилинах.
        """
        self.draw_vehicles()

    def set_sim_time(self, sim_time: float) -> None:
        """
        Встановлює поточний час через годинник симуляції.

        :param sim_time: час у хвилинах від початку доби.
        """
        self.clock.set_time(sim_time)

    def set_animation_speed(self, speed: float) -> None:
        """
        Встановлює швидкість годинника симуляції.

        :param speed: хвилини симуляції за одну реальну секунду.
        :raises ValueError: якщо швидкість некоректна.
        """
        self.clock.set_speed(speed)

    def start_animation(self) -> None:
        """Запускає симуляцію, якщо вона перебуває у стані паузи."""
        if not self.animation_running:
            self.clock.toggle()

    def pause_animation(self) -> None:
        """Призупиняє активну симуляцію."""
        if self.animation_running:
            self.clock.toggle()

    def toggle_animation(self) -> bool:
        """
        Перемикає стан симуляції між Playing та Paused.

        :return: True, якщо симуляція активна, інакше False.
        """
        self.clock.toggle()
        return self.animation_running

    def step_animation(self) -> None:
        """
        Виконує один ручний крок симуляції.

        Збільшує час відповідно до швидкості
        та тривалості одного кроку.
        """
        delta = self.clock.speed * (self.clock.period / 1000)
        self.clock.set_time(self.clock.time + delta)

    def zoom(
        self,
        factor: float,
        center_x: float | None = None,
        center_y: float | None = None,
    ) -> None:
        """
        Масштабує вміст полотна відносно заданої точки або центру.

        :param factor: коефіцієнт зміни масштабу (> 0).
        :param center_x: x-координата фокусу масштабування.
        :param center_y: y-координата фокусу масштабування.
        :raises ValueError: якщо factor <= 0.
        """
        if factor <= 0:
            raise ValueError(f"Коефіцієнт масштабування має бути додатним, отримано: {factor}")

        cur_w = float(self.winfo_width()) if self.winfo_width() > 1 else float(self.width)
        cur_h = float(self.winfo_height()) if self.winfo_height() > 1 else float(self.height)

        cx = center_x if center_x is not None else cur_w / 2.0
        cy = center_y if center_y is not None else cur_h / 2.0

        # Зсув для фокусування зуму на точці (cx, cy)
        self.offset_x = (self.offset_x + cur_w / 2.0 - cx) * factor + cx - cur_w / 2.0
        self.offset_y = (self.offset_y + cur_h / 2.0 - cy) * factor + cy - cur_h / 2.0
        self.scale *= factor

        self.draw_network()

    def zoom_in(self) -> None:
        """Збільшує масштаб на 25%."""
        self.zoom(1.25)

    def zoom_out(self) -> None:
        """Зменшує масштаб на 25%."""
        self.zoom(1.0 / 1.25)

    def pan(self, dx: float, dy: float) -> None:
        """
        Зсуває область перегляду полотна на (dx, dy).

        :param dx: зміщення по горизонталі в пікселях.
        :param dy: зміщення по вертикалі в пікселях.
        """
        self.offset_x += dx
        self.offset_y += dy
        self.draw_network()

    def toggle_labels(self, visible: bool | None = None) -> bool:
        """
        Перемикає видимість текстових підписів зупинок на полотні.

        :param visible: явний стан (True/False). Якщо None, стан інвертується.
        :return: новий стан видимості підписів.
        """
        if visible is None:
            self.show_labels = not self.show_labels
        else:
            self.show_labels = visible

        self.draw_network()
        return self.show_labels

    def _find_stop_at(self, x: float, y: float, tolerance: float = 7.0) -> Stop | None:
        """
        Шукає найближчу до точки (x, y) зупинку в межах tolerance пікселів.

        Береться саме найближча, бо на дрібному масштабі кружечки сусідніх зупинок
        перекриваються (у київському фіді є зупинки з однаковими координатами).
        """
        if not self.network:
            return None
        best: Stop | None = None
        best_d = float("inf")
        items = self.find_overlapping(x - tolerance, y - tolerance, x + tolerance, y + tolerance)
        for item in items:
            tags = self.gettags(item)
            if "stop" not in tags:
                continue
            stop = next((self.network.stops.get(t[5:]) for t in tags
                         if t.startswith("stop_") and t[5:] in self.network.stops), None)
            if stop is None:
                continue
            x1, y1, x2, y2 = self.coords(item)
            d = ((x1 + x2) / 2.0 - x) ** 2 + ((y1 + y2) / 2.0 - y) ** 2
            if d < best_d:
                best, best_d = stop, d
        return best

    def _on_mouse_down(self, event: tk.Event) -> None:
        self._drag_start_x = float(event.x)
        self._drag_start_y = float(event.y)
        self._dragged = False

    def _on_drag_motion(self, event: tk.Event) -> None:
        dx = float(event.x) - self._drag_start_x
        dy = float(event.y) - self._drag_start_y
        if abs(dx) > 2 or abs(dy) > 2:
            self._dragged = True
            self._drag_start_x = float(event.x)
            self._drag_start_y = float(event.y)
            self.pan(dx, dy)

    def _extract_leg_coords(self, trip_id: str | None, frm_id: str, to_id: str) -> list[float]:
        """Повертає екранні координати послідовності зупинок для ділянки рейсу."""
        if not self.network:
            return []
        stop_ids = [frm_id, to_id]
        trip = self.network.trips.get(trip_id) if trip_id is not None else None
        if trip:
            seq = [sid for sid, _arr, _dep in trip.stop_times]
            if frm_id in seq:
                start_i = seq.index(frm_id)
                if to_id in seq[start_i:]:
                    stop_ids = seq[start_i: seq.index(to_id, start_i) + 1]

        coords: list[float] = []
        for sid in stop_ids:
            stop = self.network.stops.get(sid)
            if stop:
                coords.extend(self.geo_to_canvas(stop.lon, stop.lat))
        return coords

    def find_route(
        self,
        origin_id: str,
        dest_id: str,
        departure_time: float | None = None,
        penalty: float | None = None,
    ) -> Journey | None:
        """Шукає найкоротший шлях між парою зупинок та підсвічує його на полотні."""
        self.origin_stop_id = origin_id
        self.destination_stop_id = dest_id
        self.selected_stop_id = dest_id
        self.current_journey = None
        self.route_error = None

        if not self.network:
            self.route_error = "Мережу не завантажено"
        else:
            dep = self.departure_time if departure_time is None else departure_time
            pen = self.transfer_penalty if penalty is None else penalty
            try:
                if self._router is None or self._router.network is not self.network:
                    self._reset_router()
                self._router.weekday = self.weekday
                if self._router.refresh_graph_if_needed():
                    self._cached_journey.cache_clear()
                self.current_journey = self._cached_journey(origin_id, dest_id, float(dep), float(pen))
            except (NetworkError, ValueError) as exc:
                self.route_error = str(exc)
                logger.warning("Шлях %s -> %s не знайдено: %s", origin_id, dest_id, exc)

        self.draw_network()
        if callable(self.on_journey_change):
            self.on_journey_change(self.current_journey, self.route_error)
        return self.current_journey

    def clear_route(self) -> None:
        """Скидає вибрану пару зупинок та підсвічений шлях."""
        self.origin_stop_id = None
        self.destination_stop_id = None
        self.selected_stop_id = None
        self.current_journey = None
        self.route_error = None
        self.draw_network()
        if callable(self.on_stop_select):
            self.on_stop_select(None)
        if callable(self.on_journey_change):
            self.on_journey_change(None, None)

    def select_stop(self, stop_id: str | None) -> Journey | None:
        """
        Обробляє вибір зупинки: перший клік задає старт, другий — фініш і запускає пошук шляху.
        Третій клік починає вибір нового маршруту.
        """
        if not self.network or stop_id is None or stop_id not in self.network.stops:
            self.clear_route()
            return None

        stop = self.network.stops[stop_id]
        starts_new_pair = (self.origin_stop_id is None or self.destination_stop_id is not None
                           or stop_id == self.origin_stop_id)
        if starts_new_pair:
            self.origin_stop_id = stop_id
            self.destination_stop_id = None
            self.selected_stop_id = stop_id
            self.current_journey = None
            self.route_error = None
            if callable(self.on_stop_select):
                self.on_stop_select(stop)
            self.draw_network()
            return None

        return self.find_route(self.origin_stop_id, stop_id)

    def _on_mouse_up(self, event: tk.Event) -> None:
        # Якщо був чистий клік без перетягування — вибираємо зупинку або пару зупинок
        if not self._dragged:
            clicked_stop = self._find_stop_at(float(event.x), float(event.y))
            if clicked_stop:
                self.select_stop(clicked_stop.stop_id)
            elif self.selected_stop_id is not None or self.origin_stop_id is not None:
                self.clear_route()

    def _on_mouse_move(self, event: tk.Event) -> None:
        hovered = self._find_stop_at(float(event.x), float(event.y))
        new_hover_id = hovered.stop_id if hovered else None
        if new_hover_id != self.hovered_stop_id:
            self.hovered_stop_id = new_hover_id
            if callable(self.on_stop_hover):
                self.on_stop_hover(hovered)
            # При наведенні оновлюємо курсор
            self.config(cursor="hand2" if hovered else "")

    def _on_mouse_wheel(self, event: tk.Event) -> None:
        if event.delta > 0:
            self.zoom(1.15, float(event.x), float(event.y))
        elif event.delta < 0:
            self.zoom(1.0 / 1.15, float(event.x), float(event.y))

    def _on_resize(self, event: tk.Event) -> None:
        if event.width > 1 and event.height > 1:
            self.width = event.width
            self.height = event.height
            self.draw_network()


class MainWindow(tk.Tk):
    """Головне графічне вікно застосунку CityMove."""

    def __init__(self, network: Network | None = None, *, max_walk_m: float = 0,
                 walk_kmh: float = 4.5, transfer_penalty: float = 5.0) -> None:
        """
        Створює вікно з полотном, панелями керування й бічною панеллю.

        :param network: мережа для відображення (None — порожнє полотно).
        :param max_walk_m: найбільша відстань пішохідного переходу при пошуку шляху.
        :param walk_kmh: швидкість ходьби, км/год.
        :param transfer_penalty: штраф за пересадку у хвилинах.
        """
        super().__init__()
        self.title("CityMove — Карта міської транспортної мережі")
        self.geometry("1050x720")
        self.minsize(750, 480)

        # Контейнер для полотна та бічної панелі деталей
        main_container = ttk.Frame(self)
        self.canvas = NetworkCanvas(main_container, network=network, max_walk_m=max_walk_m,
                                    walk_kmh=walk_kmh, transfer_penalty=transfer_penalty)
        self.canvas.on_stop_hover = self._on_stop_hover
        self.canvas.on_stop_select = self._on_stop_select
        self.canvas.on_journey_change = self._on_journey_change

        self._create_toolbar()
        self._create_animation_bar()

        # Підписка інтерфейсу на події годинника симуляції
        self.canvas.clock.subscribe("tick", self._on_sim_time_change)
        self.canvas.clock.subscribe("state", self._on_animation_state_change)

        main_container.pack(fill=tk.BOTH, expand=True)

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._create_side_panel(main_container)
        self._create_statusbar()

    def _create_toolbar(self) -> None:
        toolbar = ttk.Frame(self, padding=6)
        toolbar.pack(side=tk.TOP, fill=tk.X)

        # Навігаційні кнопки
        btn_in = ttk.Button(toolbar, text="➕ Збільшити", command=self.canvas.zoom_in)
        btn_in.pack(side=tk.LEFT, padx=2)

        btn_out = ttk.Button(toolbar, text="➖ Зменшити", command=self.canvas.zoom_out)
        btn_out.pack(side=tk.LEFT, padx=2)

        btn_center = ttk.Button(toolbar, text="🎯 Центр міста", command=self.canvas.focus_center)
        btn_center.pack(side=tk.LEFT, padx=4)

        btn_reset = ttk.Button(toolbar, text="⌂ Вся мережа", command=self.canvas.reset_view)
        btn_reset.pack(side=tk.LEFT, padx=2)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)

        # Фільтри видів транспорту
        self._filter_vars: dict[str, tk.BooleanVar] = {}
        transport_icons = {"Трамвай": "🚋 Трамваї", "Тролейбус": "🚎 Тролейбуси",
                           "Автобус": "🚌 Автобуси"}

        for t_name, label in transport_icons.items():
            var = tk.BooleanVar(value=True)
            self._filter_vars[t_name] = var
            cb = ttk.Checkbutton(toolbar, text=label, variable=var, command=self._apply_filters)
            cb.pack(side=tk.LEFT, padx=4)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)

        # Підписи зупинок
        self._labels_var = tk.BooleanVar(value=self.canvas.show_labels)
        btn_labels = ttk.Checkbutton(
            toolbar,
            text="🏷️ Підписи",
            variable=self._labels_var,
            command=lambda: self.canvas.toggle_labels(self._labels_var.get()),
        )
        btn_labels.pack(side=tk.LEFT, padx=4)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)

        # Час відправлення та скидання вибраного шляху
        ttk.Label(toolbar, text="Час відправлення:").pack(side=tk.LEFT, padx=(0, 2))
        self._time_var = tk.StringVar(value="08:00")
        time_entry = ttk.Entry(toolbar, textvariable=self._time_var, width=6)
        time_entry.pack(side=tk.LEFT, padx=2)
        time_entry.bind("<Return>", lambda _e: self._apply_time())

        btn_clear_route = ttk.Button(toolbar, text="✖ Скинути шлях",
                                     command=self.canvas.clear_route)
        btn_clear_route.pack(side=tk.LEFT, padx=4)

    def _create_animation_bar(self) -> None:
        """Створює панель керування анімацією руху транспорту (Пуск/Пауза, швидкість, час)."""
        anim_bar = ttk.Frame(self, padding=(6, 0, 6, 6))
        anim_bar.pack(side=tk.TOP, fill=tk.X)

        self.btn_play_pause = ttk.Button(
            anim_bar,
            text="▶ Пуск",
            command=self._toggle_animation,
            width=11,
        )
        self.btn_play_pause.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(anim_bar, text="Швидкість симуляції:").pack(side=tk.LEFT, padx=(0, 4))
        self._speed_var = tk.DoubleVar(value=self.canvas.animation_speed)
        self.speed_scale = tk.Scale(
            anim_bar,
            from_=0.5,
            to=20.0,
            resolution=0.5,
            orient=tk.HORIZONTAL,
            variable=self._speed_var,
            command=self._on_speed_change,
            length=160,
            showvalue=False,
        )
        self.speed_scale.pack(side=tk.LEFT, padx=(0, 6))

        self._speed_label = ttk.Label(anim_bar, text=f"{self.canvas.animation_speed:.1f} хв/с",
                                      width=9)
        self._speed_label.pack(side=tk.LEFT, padx=(0, 12))

        self._sim_time_label = ttk.Label(
            anim_bar,
            text=f"🕒 {self._format_minutes(self.canvas.sim_time)}",
            font=("TkDefaultFont", 10, "bold"),
        )
        self._sim_time_label.pack(side=tk.LEFT, padx=(0, 12))

        # День тижня: впливає і на рух транспорту, і на пошук шляху (календар рейсів)
        ttk.Label(anim_bar, text="День:").pack(side=tk.LEFT, padx=(0, 4))
        self._weekday_var = tk.StringVar(value=WEEKDAY_NAMES[self.canvas.weekday])
        self.weekday_box = ttk.Combobox(anim_bar, textvariable=self._weekday_var,
                                        values=WEEKDAY_NAMES, width=4, state="readonly")
        self.weekday_box.pack(side=tk.LEFT)
        self.weekday_box.bind("<<ComboboxSelected>>", lambda _e: self._on_weekday_change())

    def _on_weekday_change(self) -> None:
        """Застосовує вибраний у списку день тижня до симуляції та пошуку шляху."""
        self.canvas.set_weekday(WEEKDAY_NAMES.index(self._weekday_var.get()))

    def _toggle_animation(self) -> None:
        """Перемикає поточний стан годинника симуляції."""
        self.canvas.clock.toggle()

    def _on_animation_state_change(self, state: Paused | Playing) -> None:
        """
        Оновлює текст кнопки відповідно до стану симуляції.

        :param state: поточний стан годинника (Paused або Playing).
        """
        self.btn_play_pause.config(text=state.label)

    def _on_speed_change(self, value: str) -> None:
        """
        Змінює швидкість симуляції при переміщенні повзунка.

        :param value: вибране значення швидкості.
        """
        speed = max(0.5, float(value))
        self.canvas.set_animation_speed(speed)

        if hasattr(self, "_speed_label"):
            self._speed_label.config(text=f"{speed:.1f} хв/с")

    def _on_sim_time_change(self, sim_time: float) -> None:
        """
        Оновлює мітку годинника при отриманні події tick.

        :param sim_time: поточний час симуляції у хвилинах.
        """
        if hasattr(self, "_sim_time_label"):
            self._sim_time_label.config(
                text=f"🕒 {self._format_minutes(sim_time)}"
            )
        # після опівночі симуляції день тижня змінюється — показуємо новий
        day_name = WEEKDAY_NAMES[self.canvas.weekday]
        if hasattr(self, "_weekday_var") and self._weekday_var.get() != day_name:
            self._weekday_var.set(day_name)

    def destroy(self) -> None:
        """
        Зупиняє симуляцію перед закриттям головного вікна.

        Скасовує запланований таймер для коректного
        завершення роботи програми.
        """
        self.canvas.pause_animation()
        super().destroy()

    def _apply_filters(self) -> None:
        """Передає активні фільтри транспорту на полотно."""
        active = {t for t, var in self._filter_vars.items() if var.get()}
        active.add("Метро")
        self.canvas.set_transport_filter(active)

    def _create_side_panel(self, parent: ttk.Frame) -> None:
        """Створює бічну панель із деталями вибраної зупинки та легендою."""
        self.side_panel = ttk.Frame(parent, width=240, padding=10)
        self.side_panel.pack(side=tk.RIGHT, fill=tk.Y)

        title = ttk.Label(self.side_panel, text="Деталі зупинки / поїздки",
                          font=("TkDefaultFont", 11, "bold"))
        title.pack(anchor=tk.W, pady=(0, 6))

        self.info_text = tk.Text(
            self.side_panel,
            width=28,
            height=12,
            wrap=tk.WORD,
            font=("TkDefaultFont", 9),
            relief=tk.FLAT,
            bg="#f1f5f9",
            fg="#0f172a",
            padx=8,
            pady=8,
        )
        self.info_text.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        self.info_text.insert(tk.END, HINT_TEXT)
        self.info_text.config(state=tk.DISABLED)

        # Легенда
        legend_frame = ttk.LabelFrame(self.side_panel, text="Легенда транспорту", padding=8)
        legend_frame.pack(fill=tk.X, side=tk.BOTTOM)

        for name, style in TRANSPORT_STYLES.items():
            row = ttk.Frame(legend_frame)
            row.pack(fill=tk.X, pady=2)
            color_box = tk.Canvas(row, width=16, height=12, bg=style["color"], highlightthickness=0)
            color_box.pack(side=tk.LEFT, padx=(0, 6))
            ttk.Label(row, text=name, font=("TkDefaultFont", 9)).pack(side=tk.LEFT)

    def _create_statusbar(self) -> None:
        self.status = ttk.Label(
            self,
            text="",
            relief=tk.SUNKEN,
            anchor=tk.W,
            padding=4,
        )
        self.status.pack(side=tk.BOTTOM, fill=tk.X)
        self._show_default_status()

    def _show_default_status(self) -> None:
        stops_count = len(self.canvas.network.stops) if self.canvas.network else 0
        routes_count = len(self.canvas.network.routes) if self.canvas.network else 0
        self.status.config(
            text=(f"Зупинок: {stops_count} | Маршрутів: {routes_count} | "
                  "💡 Клікніть на зупинку для перегляду маршрутів")
        )

    def _on_stop_hover(self, stop: Stop | None) -> None:
        if stop:
            routes = self.canvas.stop_routes.get(stop.stop_id, [])
            routes_str = ", ".join(sorted({r.short_name for r in routes})) or "немає даних"
            self.status.config(
                text=f"🚏 {stop.name} (ID: {stop.stop_id}) | Маршрути: {routes_str}"
            )
        else:
            self._show_default_status()

    def _set_info_text(self, text: str) -> None:
        self.info_text.config(state=tk.NORMAL)
        self.info_text.delete("1.0", tk.END)
        self.info_text.insert(tk.END, text)
        self.info_text.config(state=tk.DISABLED)

    @staticmethod
    def _format_minutes(minutes: float) -> str:
        total = int(round(minutes))
        return f"{total // 60:02d}:{total % 60:02d}"

    def _apply_time(self) -> None:
        """Застосовує час з поля «Час відправлення» (HH:MM) до пошуку шляху й симуляції."""
        try:
            minutes = float(hhmm_to_minutes(self._time_var.get().strip()))
        except ScheduleError:
            self.status.config(text="Помилка: введіть час у форматі HH:MM (наприклад, 08:00)")
            return
        self.canvas.departure_time = minutes
        self.canvas.set_sim_time(minutes)

        if self.canvas.origin_stop_id and self.canvas.destination_stop_id:
            self.canvas.find_route(self.canvas.origin_stop_id, self.canvas.destination_stop_id)

    def _on_stop_select(self, stop: Stop | None) -> None:
        """Оновлює бічну інформаційну панель при виборі початкової зупинки."""
        if not stop:
            self._set_info_text(HINT_TEXT)
            self._show_default_status()
            return

        routes = self.canvas.stop_routes.get(stop.stop_id, [])
        lines_by_type: dict[str, list[str]] = {}
        for r in routes:
            t_name = r.transport.name() if hasattr(r.transport, "name") else "Інше"
            lines_by_type.setdefault(t_name, []).append(r.short_name)

        content = [
            f"🟢 Старт: {stop.name}\n",
            f"ID: {stop.stop_id}\n",
            f"Координати:\n  {stop.lat:.4f}, {stop.lon:.4f}\n\n",
            f"Маршрути ({len(routes)}):\n",
        ]
        if not lines_by_type:
            content.append("  (немає рейсів)\n")
        else:
            for t_name, nums in lines_by_type.items():
                sorted_nums = sorted(set(nums), key=lambda x: (len(x), x))
                group = TRANSPORT_PLURALS.get(t_name, t_name)
                content.append(f"• {group}:\n   {', '.join(sorted_nums)}\n")
        content.append("\n👉 Клікніть другу зупинку, щоб побудувати маршрут.")
        self._set_info_text("".join(content))
        self.status.config(text=f"Звідки: {stop.name} — оберіть кінцеву зупинку")

    def _on_journey_change(self, journey: Journey | None, error: str | None) -> None:
        """Виводить деталі знайденої поїздки або помилку маршрутизації у бічну панель."""
        canvas = self.canvas
        if not canvas.network or not canvas.origin_stop_id or not canvas.destination_stop_id:
            return

        orig = self.canvas.network.stops.get(self.canvas.origin_stop_id)
        dest = self.canvas.network.stops.get(self.canvas.destination_stop_id)
        orig_name = orig.name if orig else self.canvas.origin_stop_id
        dest_name = dest.name if dest else self.canvas.destination_stop_id
        day = WEEKDAY_NAMES[self.canvas.weekday]

        if error or journey is None:
            msg = error or "Маршрут не знайдено"
            self._set_info_text(f"🟢 Звідки: {orig_name}\n🟣 Куди:   {dest_name}\n\n❌ {msg}")
            self.status.config(text=f"Маршрут не знайдено: {orig_name} -> {dest_name}")
            return

                # Обчислюємо загальну тривалість поїздки
        dur = journey.arrival - self.canvas.departure_time

        # Визначаємо фактичний час першого відправлення
        first_dep = (
            journey.legs[0][3]
            if journey.legs
            else self.canvas.departure_time
        )

        # Обчислюємо час безпосередньо в транспорті
        ride_time = sum(
            arr - dep
            for trip_id, _, _, dep, arr in journey.legs if trip_id is not None
        )
        walk_time = sum(arr - dep for trip_id, _, _, dep, arr in journey.legs if trip_id is None)

        # Обчислюємо час очікування з урахуванням пересадок
        wait_time = dur - ride_time - walk_time

        lines = [
            f"🟢 Звідки: {orig_name}\n",
            f"🟣 Куди:   {dest_name}\n\n",
            f"Початок пошуку: {self._format_minutes(self.canvas.departure_time)} ({day})\n",
            f"Відправлення: {self._format_minutes(first_dep)}\n",
            f"Прибуття: {self._format_minutes(journey.arrival)}\n\n",
            f"Очікування: {wait_time:.0f} хв\n",
            f"Час у транспорті: {ride_time:.0f} хв\n",
            *([f"Час пішки: {walk_time:.0f} хв\n"] if walk_time else []),
            f"Загальний час: {dur:.0f} хв\n",
            f"Пересадок: {journey.transfers}\n\n",
            "Ділянки поїздки:\n",
        ]
        for idx, (trip_id, frm, to, dep, arr) in enumerate(journey.legs, 1):
            trip = self.canvas.network.trips.get(trip_id) if trip_id is not None else None
            if trip:
                r = trip.route
                title = f"{r.transport.name()} №{r.short_name}"
            else:
                title = trip_id if trip_id is not None else "Пішки"
            frm_n = self.canvas.network.stops[frm].name if frm in self.canvas.network.stops else frm
            to_n = self.canvas.network.stops[to].name if to in self.canvas.network.stops else to
            lines.append(
                f"{idx}. {title}\n"
                f"   {frm_n} ({self._format_minutes(dep)}) -> "
                f"{to_n} ({self._format_minutes(arr)})\n"
            )

        self._set_info_text("".join(lines))
        self.status.config(
            text=(f"Маршрут: {orig_name} -> {dest_name} | "
                  f"Прибуття {self._format_minutes(journey.arrival)}, "
                  f"пересадок: {journey.transfers}")
        )


def create_window(network: Network | None = None, settings: Settings | None = None) -> MainWindow:
    """
    Створює головне вікно з параметрами пошуку з Settings (штраф, ходьба пішки).

    :param network: мережа для відображення.
    :param settings: налаштування; None — прочитати config.json.
    """
    settings = settings or Settings.load()
    return MainWindow(network=network,
                      max_walk_m=float(settings.max_walking_distance_m),
                      walk_kmh=float(settings.walking_speed_kmh),
                      transfer_penalty=float(settings.transfer_penalty_min))


def run_gui(network: Network | None = None, settings: Settings | None = None) -> None:
    """Запускає головне вікно графічного інтерфейсу й цикл обробки подій tkinter."""
    create_window(network, settings).mainloop()


def main(argv: list[str] | None = None) -> int:
    """
    Точка входу ``python -m src.citymove.ui [--feed ШЛЯХ]`` (Composition Root).

    Створює Settings, налаштовує журнал, завантажує фід і відкриває вікно.
    Повертає 0 після закриття вікна або 1, якщо фід не вдалося завантажити.
    """
    from .dataio import load_network  # імпорт тут, щоб модуль ui не залежав від dataio

    settings = Settings.load()
    parser = argparse.ArgumentParser(prog="python -m src.citymove.ui",
                                     description="Графічний інтерфейс CityMove")
    parser.add_argument("--feed", default=str(settings.feed_path),
                        help="папка або .zip з GTFS-фідом (за замовчуванням із config.json)")
    args = parser.parse_args(argv)

    setup_logging(settings.log_level)
    try:
        network = load_network(args.feed)
    except (NetworkError, OSError, ValueError) as exc:
        logger.error("Не вдалося завантажити фід %s: %s", args.feed, exc)
        print(f"Помилка: {exc}", file=sys.stderr)
        return 1
    run_gui(network, settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
