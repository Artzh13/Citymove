"""Гістограма інтервалів і діаграма популярності зупинок."""
import pandas as pd
from matplotlib.figure import Figure

from .base import BaseChart
from .style import BACKGROUND, PRIMARY_COLOR


class HeadwayHistogramChart(BaseChart):
    """Графік 1: гістограма розподілу інтервалів руху."""
    title, xlabel, ylabel = "Розподіл інтервалів руху", "Інтервал між рейсами, хв", "Кількість інтервалів, шт"

    def __init__(self, values: list[int], bin_size: int = 5) -> None:
        self.values = values
        self.bin_size = bin_size

    def _validate(self) -> None:
        if not self.values:
            raise ValueError("Немає інтервалів для побудови гістограми")

    def _prepare_data(self) -> list[int]:
        return self.values

    def _draw(self, fig: Figure, ax, data: list[int]) -> None:
        ax.hist(data, bins=range(0, max(data) + self.bin_size, self.bin_size), color=PRIMARY_COLOR,
                edgecolor=BACKGROUND, linewidth=2)


class BusiestStopsChart(BaseChart):
    """Графік 2: стовпчикова діаграма Top-N найзавантаженіших зупинок (найбільша — зверху)."""
    xlabel = "Кількість з'єднань, шт"

    def __init__(self, stops: list[tuple[str, int]]) -> None:
        self.stops = stops
        self.title = f"Top-{len(stops)} найзавантаженіших зупинок"

    def _validate(self) -> None:
        if not self.stops:
            raise ValueError("Немає зупинок для побудови діаграми")

    def _prepare_data(self) -> list[tuple[str, int]]:
        return self.stops[::-1]

    def _draw(self, fig: Figure, ax, data: list[tuple[str, int]]) -> None:
        bars = ax.barh([name for name, _ in data], [count for _, count in data], color=PRIMARY_COLOR)
        ax.bar_label(bars, padding=4)
        ax.grid(axis="y", visible=False)


def plot_headway_histogram(headways: list[int], bin_size: int = 5) -> Figure:
    """Графік 1: гістограма розподілу інтервалів руху (обгортка над HeadwayHistogramChart)"""
    return HeadwayHistogramChart(headways, bin_size).build()


def plot_busiest_stops(stops: list[tuple[str, int]]) -> Figure:
    """Графік 2: стовпчикова діаграма Top-N найзавантаженіших зупинок (обгортка над BusiestStopsChart)"""
    return BusiestStopsChart(stops).build()
