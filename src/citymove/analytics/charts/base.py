"""Шаблон побудови графіків CityMove."""
from abc import ABC, abstractmethod

import pandas as pd
from matplotlib.figure import Figure

from .style import new_axes


class BaseChart(ABC):
    """
    Абстрактний базовий клас для побудови графіків у єдиному стилі.
    Реалізує патерн Template Method через метод build().
    """
    title: str = ""
    xlabel: str = ""
    ylabel: str = ""
    def build(self) -> Figure:
        """Шаблонний метод: фіксує порядок кроків побудови будь-якого графіка."""
        self._validate()
        data = self._prepare_data()
        fig, ax = new_axes(self.title, self.xlabel, self.ylabel)
        self._draw(fig, ax, data)
        self._finalize(fig, ax, data)
        return fig
    @abstractmethod
    def _validate(self) -> None:
        """Перевіряє вхідні параметри та наявність даних."""
    @abstractmethod
    def _prepare_data(self) -> pd.DataFrame:
        """Готує DataFrame для відмальовки."""
    @abstractmethod
    def _draw(self, fig: Figure, ax, data: pd.DataFrame) -> None:
        """Малює графік на переданих осях ax."""
    def _finalize(self, fig: Figure, ax, data: pd.DataFrame) -> None:
        """Спільне фінальне оформлення (може бути перевизначене в підкласах)."""
        fig.tight_layout()
