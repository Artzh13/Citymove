"""Публічний API пакета analytics."""
from .tables import (
    stop_info_table,
    print_stop_info,
    departure_board_table,
    print_departures_board,
    print_depatrures_board,
    route_intervals_table,
    print_route_intervals,
    console_report_table,
    generate_console_report,
    route_summary_table,
    print_route_summary,
)
from .stats import (
    route_headways,
    busiest_stops,
    calculate_route_intervals,
)
from .frames import (
    NetworkFrames,
)
from .pipeline import (
    add_hour,
    trips_by_route_hour,
    trips_by_weekday_hour,
    headways,
)
from .scenarios import (
    Scenario,
    DayScenario,
    ExtraRouteScenario,
    compare_scenarios,
    compare_service_scenarios,
    plot_scenario_hourly_comparison,
)
from .report import AccessibilityReport, nearest_stop
from .charts import (
    CHARTS,
    PRIMARY_COLOR,
    SERIES_COLORS,
    BACKGROUND,
    CITYMOVE_STYLE,
    GRID_COLOR,
    TEXT_COLOR,
    BaseChart,
    BusiestStopsChart,
    HeadwayHistogramChart,
    TimeSpaceChart,
    TravelTimeHeatmapChart,
    add_legend,
    new_axes,
    plot_busiest_stops,
    plot_headway_histogram,
    plot_time_space_diagram,
    plot_travel_time_heatmap,
    travel_times_from_center,
)
