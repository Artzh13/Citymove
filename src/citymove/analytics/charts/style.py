"""Спільні кольори та оформлення графіків CityMove."""
import matplotlib.pyplot as plt

from ...domain import minutes_to_hhmm


SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]


PRIMARY_COLOR, BACKGROUND, TEXT_COLOR, GRID_COLOR = SERIES_COLORS[0], "#fcfcfb", "#52514e", "#e4e3df"


CITYMOVE_STYLE = {
    "figure.figsize": (10, 6), "figure.facecolor": BACKGROUND, "axes.facecolor": BACKGROUND,
    "axes.titlesize": 15, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.labelcolor": TEXT_COLOR, "axes.edgecolor": GRID_COLOR, "axes.grid": True, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "axes.prop_cycle": plt.cycler(color=SERIES_COLORS),
    "grid.color": GRID_COLOR, "xtick.color": TEXT_COLOR, "ytick.color": TEXT_COLOR, "legend.frameon": False,
}


def new_axes(title: str, xlabel: str = "", ylabel: str = ""):
    """Створює порожній графік у стилі CityMove та повертає (fig, ax)"""
    with plt.rc_context(CITYMOVE_STYLE):
        fig, ax = plt.subplots()
        ax.set(title=title, xlabel=xlabel, ylabel=ylabel)
    return fig, ax


def add_legend(ax, **kwargs):
    """Додає легенду в стилі CityMove (стиль з new_axes діє лише під час створення осей, тому легенду оформлюємо тут)"""
    return ax.legend(**{"frameon": False, "labelcolor": TEXT_COLOR, **kwargs})


def _format_minutes_hhmm(minutes: float, _pos: int = 0) -> str:
    """Форматує хвилини від опівночі у вигляд ГГ:ХХ для підписів осі часу."""
    return minutes_to_hhmm(minutes)
