"""Обробка подій миші та зміни розміру карти."""
import tkinter as tk
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .map_view import NetworkCanvas


class MapController:
    """Передає дії користувача моделі та полотну."""

    def __init__(self, view: "NetworkCanvas") -> None:
        self.view = view

    def bind(self) -> None:
        """Підключає події карти до обробників."""
        view = self.view
        view.bind("<ButtonPress-1>", self.mouse_down)
        view.bind("<B1-Motion>", self.drag_motion)
        view.bind("<ButtonRelease-1>", self.mouse_up)
        view.bind("<Motion>", self.mouse_move)
        view.bind("<MouseWheel>", self.mouse_wheel)
        view.bind("<Button-4>", lambda event: view.zoom(1.15, event.x, event.y))
        view.bind("<Button-5>", lambda event: view.zoom(1 / 1.15, event.x, event.y))
        view.bind("<Configure>", self.resize)

    def mouse_down(self, event: tk.Event) -> None:
        view = self.view
        view._drag_start_x = float(event.x)
        view._drag_start_y = float(event.y)
        view._dragged = False

    def drag_motion(self, event: tk.Event) -> None:
        view = self.view
        dx = float(event.x) - view._drag_start_x
        dy = float(event.y) - view._drag_start_y
        if abs(dx) > 2 or abs(dy) > 2:
            view._dragged = True
            view._drag_start_x = float(event.x)
            view._drag_start_y = float(event.y)
            view.pan(dx, dy)

    def mouse_up(self, event: tk.Event) -> None:
        view = self.view
        # Якщо був чистий клік без перетягування — вибираємо зупинку або пару зупинок
        if not view._dragged:
            clicked_stop = view._find_stop_at(float(event.x), float(event.y))
            if clicked_stop:
                view.select_stop(clicked_stop.stop_id)
            elif view.selected_stop_id is not None or view.origin_stop_id is not None:
                view.clear_route()

    def mouse_move(self, event: tk.Event) -> None:
        view = self.view
        hovered = view._find_stop_at(float(event.x), float(event.y))
        new_hover_id = hovered.stop_id if hovered else None
        if new_hover_id != view.hovered_stop_id:
            view.hovered_stop_id = new_hover_id
            if callable(view.on_stop_hover):
                view.on_stop_hover(hovered)
            # При наведенні оновлюємо курсор
            view.config(cursor="hand2" if hovered else "")

    def mouse_wheel(self, event: tk.Event) -> None:
        view = self.view
        if event.delta > 0:
            view.zoom(1.15, float(event.x), float(event.y))
        elif event.delta < 0:
            view.zoom(1.0 / 1.15, float(event.x), float(event.y))

    def resize(self, event: tk.Event) -> None:
        view = self.view
        if event.width > 1 and event.height > 1:
            view.width = event.width
            view.height = event.height
            view.viewport.width = event.width
            view.viewport.height = event.height
            view.draw_network()
