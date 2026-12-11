"""Географічна проєкція, масштабування й панорамування карти."""

from collections.abc import Iterable
from math import cos, radians

from ..domain import Stop


class Viewport:
    """Перетворює координати без залежності від графічних віджетів."""

    def __init__(self, width: float, height: float, padding: float = 35.0) -> None:
        self.width, self.height, self.padding = width, height, padding
        self.set_bounds(())
        self.fit(width, height)

    def set_bounds(self, stops: Iterable[Stop]) -> None:
        """Встановлює межі карти за координатами зупинок."""
        points = [(stop.lon, stop.lat) for stop in stops]
        if not points:
            self.min_lon = self.max_lon = self.min_lat = self.max_lat = 0.0
        else:
            lons, lats = zip(*points)
            self.min_lon, self.max_lon = min(lons), max(lons)
            self.min_lat, self.max_lat = min(lats), max(lats)
        self.cos_lat = max(cos(radians((self.min_lat + self.max_lat) / 2)), 0.01)

    def fit(self, width: float, height: float) -> None:
        """Вміщує географічні межі карти у задані розміри полотна."""
        self.width, self.height = width, height
        self.scale = 1.0
        self.offset_x = self.offset_y = 0.0
        span_x = self.max_lon - self.min_lon
        span_y = self.max_lat - self.min_lat
        if span_x < 1e-9 and span_y < 1e-9:
            self.base_scale = 1.0
            self.base_x, self.base_y = width / 2, height / 2
            return
        span_x, span_y = max(span_x * self.cos_lat, 1e-6), max(span_y, 1e-6)
        avail_w = max(width - 2 * self.padding, 10.0)
        avail_h = max(height - 2 * self.padding, 10.0)
        self.base_scale = min(avail_w / span_x, avail_h / span_y)
        self.base_x = self.padding + (avail_w - span_x * self.base_scale) / 2
        self.base_y = self.padding + (avail_h - span_y * self.base_scale) / 2

    def to_screen(self, lon: float, lat: float) -> tuple[float, float]:
        """Перетворює довготу й широту на координати полотна."""
        x = (lon - self.min_lon) * self.cos_lat * self.base_scale + self.base_x
        y = self.height - ((lat - self.min_lat) * self.base_scale + self.base_y)
        cx, cy = self.width / 2, self.height / 2
        return ((x - cx) * self.scale + cx + self.offset_x,
                (y - cy) * self.scale + cy + self.offset_y)

    def to_geo(self, x: float, y: float) -> tuple[float, float]:
        """Повертає довготу й широту для точки на полотні."""
        cx, cy = self.width / 2, self.height / 2
        x = (x - cx - self.offset_x) / self.scale + cx
        y = (y - cy - self.offset_y) / self.scale + cy
        return ((x - self.base_x) / (self.base_scale * self.cos_lat) + self.min_lon,
                (self.height - y - self.base_y) / self.base_scale + self.min_lat)

    def zoom_at(self, factor: float, x: float, y: float) -> None:
        """Масштабує карту, зберігаючи точку під курсором."""
        if factor <= 0:
            raise ValueError(f"Коефіцієнт масштабування має бути додатним, отримано: {factor}")
        cx, cy = self.width / 2, self.height / 2
        self.offset_x = (self.offset_x + cx - x) * factor + x - cx
        self.offset_y = (self.offset_y + cy - y) * factor + y - cy
        self.scale *= factor

    def pan(self, dx: float, dy: float) -> None:
        """Зсуває карту на задану кількість пікселів."""
        self.offset_x += dx
        self.offset_y += dy
