"""Публічні графіки та їхній реєстр."""
from .base import BaseChart
from .basic import (
    BusiestStopsChart, HeadwayHistogramChart, plot_busiest_stops, plot_headway_histogram,
)
from .heatmap import TravelTimeHeatmapChart, plot_travel_time_heatmap, travel_times_from_center
from .style import BACKGROUND, CITYMOVE_STYLE, GRID_COLOR, PRIMARY_COLOR, SERIES_COLORS, TEXT_COLOR, add_legend, new_axes
from .timespace import TimeSpaceChart, plot_time_space_diagram


CHARTS: dict[str, type[BaseChart]] = {
    "headways": HeadwayHistogramChart,
    "busiest": BusiestStopsChart,
    "timespace": TimeSpaceChart,
    "heatmap": TravelTimeHeatmapChart,
}
