"""Панель відомостей про зупинку та знайдений маршрут."""
import tkinter as tk
from tkinter import ttk

from ..core import Journey
from ..domain import Stop, minutes_to_hhmm
from .map_view import NetworkCanvas
from .style import HINT_TEXT, TRANSPORT_PLURALS, WEEKDAY_NAMES


class InfoPanel:
    """Оновлює текст і стан після вибору зупинки або пошуку маршруту."""

    def __init__(self, canvas: NetworkCanvas, info_text: tk.Text, status: ttk.Label) -> None:
        self.canvas, self.info_text, self.status = canvas, info_text, status

    def show_selection(self, stop_id: str | None) -> None:
        """Показує вибрану початкову зупинку або загальну підказку."""
        if self.canvas.destination_stop_id is None:
            network = self.canvas.network
            stop = network.stops.get(stop_id) if network is not None and stop_id else None
            self._on_stop_select(stop)

    def show_journey(self, result: tuple[Journey | None, str | None]) -> None:
        """Показує поїздку або помилку пошуку."""
        self._on_journey_change(*result)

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
        return minutes_to_hhmm(minutes)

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
