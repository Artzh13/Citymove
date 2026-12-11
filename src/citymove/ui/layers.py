"""Шари транспортної карти."""
import tkinter as tk

import math
from typing import TYPE_CHECKING

from .style import (
    DEFAULT_STYLE, HIGHLIGHT_COLOR, HIGHLIGHT_ROUTE_COLOR, JOURNEY_COLOR, LABEL_COLOR,
    ORIGIN_COLOR, STOP_FILL, STOP_HUB_FILL, STOP_OUTLINE, TRANSPORT_STYLES, transport_name,
)

if TYPE_CHECKING:
    from .map_view import NetworkCanvas


class Layer:
    """Шар карти, що малює один тип об'єктів на полотні."""

    def __init__(self, canvas: "NetworkCanvas") -> None:
        self.canvas = canvas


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


class SegmentsLayer(Layer):
    """Шар транспортної карти."""

    def draw(self) -> None:
        canvas = self.canvas
        # Визначаємо маршрути, пов'язані з вибраною зупинкою (для підсвічування)
        active_route_ids: set[str] = set()
        if canvas.selected_stop_id and canvas.selected_stop_id in canvas.stop_routes:
            active_route_ids = {r.route_id for r in canvas.stop_routes[canvas.selected_stop_id]}

        # 1. Сортуємо маршрути за пріоритетом шарів (Автобуси знизу, Трамваї та Метро зверху)
        sorted_routes = sorted(
            canvas.network.routes.values(),
            key=lambda r: TRANSPORT_STYLES.get(transport_name(r), DEFAULT_STYLE)["z"],
        )

        # 2. Малюємо лінії маршрутів з урахуванням усіх варіантів рейсів
        for route in sorted_routes:
            kind = transport_name(route)

            if kind and kind not in canvas.enabled_transports:
                continue

            style = TRANSPORT_STYLES.get(kind, DEFAULT_STYLE)
            is_active = route.route_id in active_route_ids

            line_color = HIGHLIGHT_ROUTE_COLOR if is_active else style["color"]
            line_width = style["width"] + 2.0 if is_active else style["width"]

            # Отримуємо унікальні послідовності зупинок маршруту
            for pattern in canvas._get_route_patterns(route):
                coords: list[float] = []

                # Перетворюємо координати зупинок на координати полотна
                for stop_id in pattern:
                    stop = canvas.network.stops.get(stop_id)

                    if stop:
                        coords.extend(
                            canvas.geo_to_canvas(stop.lon, stop.lat)
                        )

                # Малюємо окрему лінію для кожного варіанта маршруту
                if len(coords) >= 4:
                    canvas.create_line(
                        coords,
                        fill=line_color,
                        width=line_width,
                        capstyle=tk.ROUND,
                        joinstyle=tk.ROUND,
                        tags=("route", f"route_{route.route_id}"),
                    )


class JourneyLayer(Layer):
    """Шар транспортної карти."""

    def draw(self) -> None:
        canvas = self.canvas
        # 2.1. Підсвічуємо знайдений найкоротший шлях (якщо вибрана пара зупинок)
        if canvas.current_journey:
            for leg_idx, leg in enumerate(canvas.current_journey.legs):
                trip_id, frm_id, to_id, _dep, _arr = leg
                leg_coords = canvas._extract_leg_coords(trip_id, frm_id, to_id)
                if len(leg_coords) >= 4:
                    canvas.create_line(
                        leg_coords,
                        fill=JOURNEY_COLOR,
                        width=5.5,
                        capstyle=tk.ROUND,
                        joinstyle=tk.ROUND,
                        dash=(6, 4) if trip_id is None else (),
                        tags=("journey", "journey_leg", f"journey_leg_{leg_idx}"),
                    )


class StopsLayer(Layer):
    """Шар транспортної карти."""

    def draw(self) -> None:
        canvas = self.canvas
        # 3. Динамічний розмір зупинки (зростає при наближенні)
        current_radius = max(3.5, min(8.5, canvas.base_stop_radius * math.sqrt(canvas.scale)))

        # 4. Малюємо зупинки (лише для активних видів транспорту; зупинки без маршрутів не ховаємо)
        visible_stops = [
            (sid, stop)
            for sid, stop in canvas.network.stops.items()
            if not canvas.stop_routes.get(sid)
            or any(
                transport_name(r) in canvas.enabled_transports
                for r in canvas.stop_routes[sid]
            )
        ]
        for stop_id, stop in visible_stops:
            x, y = canvas.geo_to_canvas(stop.lon, stop.lat)
            r = current_radius

            # Перевіряємо, чи це пересадковий вузол (кілька маршрутів)
            routes_count = len(canvas.stop_routes.get(stop_id, []))
            is_hub = routes_count >= 2
            is_origin = stop_id == canvas.origin_stop_id
            is_dest = stop_id == canvas.destination_stop_id
            is_selected = stop_id == canvas.selected_stop_id
            is_hovered = stop_id == canvas.hovered_stop_id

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

            canvas.create_oval(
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
        label_state = tk.NORMAL if canvas.show_labels else tk.HIDDEN
        drawn_names: set[str] = set()

        for stop_id, stop in visible_stops:
            x, y = canvas.geo_to_canvas(stop.lon, stop.lat)
            r = current_radius

            # Якщо підписи увімкнено, малюємо лише один підпис для зупинок з однаковою назвою
            if canvas.show_labels:
                if stop.name in drawn_names:
                    # Створюємо прихований підпис для збереження тегів тестування
                    canvas.create_text(
                        x, y, text=stop.name, state=tk.HIDDEN,
                        tags=("stop_label", f"label_{stop_id}")
                    )
                    continue
                drawn_names.add(stop.name)

            # Тіньова підкладка для високої читабельності
            if canvas.show_labels:
                canvas.create_text(
                    x + r + 5,
                    y + 1,
                    text=stop.name,
                    anchor=tk.W,
                    font=("TkDefaultFont", 8, "bold"),
                    fill="#ffffff",
                    state=label_state,
                    tags="label_shadow",
                )

            canvas.create_text(
                x + r + 4,
                y,
                text=stop.name,
                anchor=tk.W,
                font=("TkDefaultFont", 8),
                fill=LABEL_COLOR,
                state=label_state,
                tags=("stop_label", f"label_{stop_id}"),
            )
