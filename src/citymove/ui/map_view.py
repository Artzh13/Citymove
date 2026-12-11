"""Полотно транспортної карти."""
import math
import tkinter as tk
from typing import Any

from ..core import Journey, TransportRouter
from ..domain import Network, NetworkError, Route, Stop
from ..infra import Settings, logger
from ..service import CityMoveService
from .controller import MapController
from .layers import JourneyLayer, SegmentsLayer, StopsLayer, VehiclesLayer
from .simulation import Playing, SimulationClock, positions_at
from .state import AppState
from .viewport import Viewport
from .style import CANVAS_BG, DEFAULT_STYLE, TRANSPORT_STYLES, transport_name


class MapView(tk.Canvas):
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
        service: CityMoveService | None = None,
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
        self.network: Network | None = service.network if service is not None else network
        self._service = service
        self._router: TransportRouter | None = None
        self._max_walk_m = max_walk_m
        self._walk_kmh = walk_kmh
        self._cached_journey = None  # memoize-обгортка над пошуком; створюється в _reset_router()

        self.viewport = Viewport(width, height)
        self.show_labels: bool = True
        self.base_stop_radius: float = 4.5

        # Фільтр увімкнених видів транспорту
        self.enabled_transports: set[str] = {"Метро", "Трамвай", "Тролейбус", "Автобус"}

        # Вибрана та підсвічена зупинка, пара для побудови маршруту
        self.selected_stop_id: str | None = None
        self.hovered_stop_id: str | None = None
        self.state = AppState()
        self.route_error: str | None = None
        self.transfer_penalty: float = float(transfer_penalty)
        self.on_stop_select: Any = None
        self.on_stop_hover: Any = None
        self.on_journey_change: Any = None

        # Кеш маршрутів для кожної зупинки: {stop_id: [Route, ...]}
        self.stop_routes: dict[str, list[Route]] = {}
        # Кеш унікальних послідовностей зупинок маршрутів
        self.route_patterns: dict[str, set[tuple[str, ...]]] = {}

        # Координати для перетягування мишею
        self._drag_start_x: float = 0.0
        self._drag_start_y: float = 0.0
        self._dragged: bool = False

        # Годинник симуляції руху транспорту
        self.clock = SimulationClock(self)

        # Графічний шар рухомих транспортних засобів
        self.vehicles_layer = VehiclesLayer(self)
        self.segments_layer = SegmentsLayer(self)
        self.journey_layer = JourneyLayer(self)
        self.stops_layer = StopsLayer(self)
        self.controller = MapController(self)

        # Підписка полотна на оновлення часу симуляції
        self.clock.subscribe("tick", self._on_clock_tick)



        self._bind_events()

        if self.network is not None:
            self.set_network(self.network)

    def _bind_events(self) -> None:
        self.controller.bind()

    def set_network(self, network: Network) -> None:
        """
        Встановлює нову мережу для відображення та центрує полотно.

        :param network: об'єкт Network.
        """
        self.network = network
        if self._service is not None and self._service.network is network:
            self.clear_route_cache()
        self._reset_router()
        self.selected_stop_id = None
        self.hovered_stop_id = None
        self.origin_stop_id = None
        self.destination_stop_id = None
        self.current_journey = None
        self.route_error = None

        # Використовуємо доменний індекс рейсів. Мережі без рейсів можуть показати план маршрутів.
        self.stop_routes.clear()
        if self._service is not None:
            if network.trips:
                self.stop_routes = {sid: self._service.routes_at(sid) for sid in network.stops}
            else:
                for route in network.routes.values():
                    for sid in set(route.stops):
                        self.stop_routes.setdefault(sid, []).append(route)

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
            self._service = None
            return
        if self._service is None or self._service.network is not self.network:
            settings = Settings(transfer_penalty_min=self.transfer_penalty,
                                max_walking_distance_m=self._max_walk_m,
                                walking_speed_kmh=self._walk_kmh)
            self._service = CityMoveService(self.network, settings)
        cached = self._service.routing(self.weekday)
        self._router = cached.router
        self._cached_journey = cached.search

    def clear_route_cache(self) -> None:
        """Очищає кеш шляхів і перебудовує граф після ручної зміни мережі."""
        if self._service is not None:
            self._service.routing(self.weekday).clear()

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
        self.viewport.set_bounds(self.network.stops.values() if self.network is not None else ())

    def _canvas_size(self) -> tuple[float, float]:
        return (float(self.winfo_width() if self.winfo_width() > 1 else self.width),
                float(self.winfo_height() if self.winfo_height() > 1 else self.height))

    @property
    def scale(self) -> float:
        return self.viewport.scale

    @property
    def offset_x(self) -> float:
        return self.viewport.offset_x

    @property
    def offset_y(self) -> float:
        return self.viewport.offset_y

    def reset_view(self) -> None:
        """Вміщує всі зупинки в полотно."""
        self.viewport.fit(*self._canvas_size())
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
        self.viewport.pan(cur_w / 2 - target_x, cur_h / 2 - target_y)
        self.zoom(2.3, cur_w / 2.0, cur_h / 2.0)

    def set_transport_filter(self, enabled_types: set[str]) -> None:
        """
        Встановлює набір увімкнених видів транспорту та оновлює полотно.

        :param enabled_types: множина назв транспорту, наприклад {"Трамвай", "Тролейбус"}.
        """
        self.enabled_transports = set(enabled_types)
        self.draw_network()

    def geo_to_canvas(self, lon: float, lat: float) -> tuple[float, float]:
        """Перетворює довготу й широту на координати полотна."""
        return self.viewport.to_screen(lon, lat)

    def canvas_to_geo(self, x: float, y: float) -> tuple[float, float]:
        """Повертає довготу і широту для заданої точки полотна."""
        return self.viewport.to_geo(x, y)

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

        self.segments_layer.draw()
        self.journey_layer.draw()
        self.stops_layer.draw()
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
            self._service or self.network, self.clock.time, self.clock.weekday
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

    def zoom(self, factor: float, center_x: float | None = None,
             center_y: float | None = None) -> None:
        """Масштабує карту відносно заданої точки або центру."""
        width, height = self._canvas_size()
        self.viewport.width, self.viewport.height = width, height
        self.viewport.zoom_at(factor, width / 2 if center_x is None else center_x,
                              height / 2 if center_y is None else center_y)
        self.draw_network()

    def zoom_in(self) -> None:
        """Збільшує масштаб на 25%."""
        self.zoom(1.25)

    def zoom_out(self) -> None:
        """Зменшує масштаб на 25%."""
        self.zoom(1.0 / 1.25)

    def pan(self, dx: float, dy: float) -> None:
        """Зсуває карту на задану кількість пікселів."""
        self.viewport.pan(dx, dy)
        self.move("all", dx, dy)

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
        self.controller.mouse_down(event)

    def _on_drag_motion(self, event: tk.Event) -> None:
        self.controller.drag_motion(event)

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
                if self._service is None or self._service.network is not self.network:
                    self._reset_router()
                self.current_journey = self._service.journey(
                    origin_id, dest_id, float(dep), float(pen), self.weekday,
                )
            except (NetworkError, ValueError) as exc:
                self.route_error = str(exc)
                logger.warning("Шлях %s -> %s не знайдено: %s", origin_id, dest_id, exc)

        self.draw_network()
        self.state.set_journey(self.current_journey, self.route_error)
        if callable(self.on_journey_change):
            self.on_journey_change(self.current_journey, self.route_error)
        return self.current_journey

    def clear_route(self) -> None:
        """Скидає вибрану пару зупинок та підсвічений шлях."""
        self.state.clear()
        self.selected_stop_id = None
        self.current_journey = None
        self.route_error = None
        self.draw_network()
        self.state.set_journey(None)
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
        self.state.select(stop_id)
        if self.destination_stop_id is None:
            self.selected_stop_id = stop_id
            self.current_journey = None
            self.route_error = None
            if callable(self.on_stop_select):
                self.on_stop_select(stop)
            self.draw_network()
            return None

        return self.find_route(self.origin_stop_id, stop_id)

    @property
    def origin_stop_id(self) -> str | None:
        return self.state.origin

    @origin_stop_id.setter
    def origin_stop_id(self, value: str | None) -> None:
        self.state.origin = value

    @property
    def destination_stop_id(self) -> str | None:
        return self.state.destination

    @destination_stop_id.setter
    def destination_stop_id(self, value: str | None) -> None:
        self.state.destination = value

    @property
    def current_journey(self) -> Journey | None:
        return self.state.journey

    @current_journey.setter
    def current_journey(self, value: Journey | None) -> None:
        self.state.journey = value

    @property
    def departure_time(self) -> float:
        return self.state.time

    @departure_time.setter
    def departure_time(self, value: float) -> None:
        self.state.time = value

    def _on_mouse_up(self, event: tk.Event) -> None:
        self.controller.mouse_up(event)

    def _on_mouse_move(self, event: tk.Event) -> None:
        self.controller.mouse_move(event)

    def _on_mouse_wheel(self, event: tk.Event) -> None:
        self.controller.mouse_wheel(event)

    def _on_resize(self, event: tk.Event) -> None:
        self.controller.resize(event)


NetworkCanvas = MapView
