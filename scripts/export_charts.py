"""
Експорт усіх графіків CityMove у PNG для слайдів Демонстрації 2 (docs/img/).

Графіки беруться з реєстру analytics.CHARTS, тому стиль і підписи осей ті самі, що й у report.ipynb.
Запуск із кореня репозиторію:

    python -m scripts.export_charts                       # київський фід data/gtfs_static
    python -m scripts.export_charts --feed data/gtfs_static --out docs/img
"""
import argparse
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # без вікон
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.citymove.analytics import (
    CHARTS, AccessibilityReport, NetworkFrames, busiest_stops, nearest_stop,
    plot_scenario_hourly_comparison, route_headways,
)
from src.citymove.dataio import load_network
from src.citymove.infra import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Експорт графіків CityMove у PNG")
    parser.add_argument("--feed", default=str(ROOT / "data" / "gtfs_static"), help="папка GTFS-фіду")
    parser.add_argument("--out", default=str(ROOT / "docs" / "img"), help="куди зберегти PNG")
    args = parser.parse_args()

    feed, out = Path(args.feed), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    network = load_network(feed)
    frames = NetworkFrames(network)

    weekday = network.calendar.services_on(0)
    weekend = network.calendar.services_on(6)
    top_route = frames.trips.loc[frames.trips["service_id"].isin(weekday), "route_id"].value_counts().idxmax()
    settings = Settings.load()
    center = nearest_stop(network, settings.center)
    accessibility = AccessibilityReport(network, center, walk_kmh=settings.walking_speed_kmh)

    charts = {
        "1_headways": CHARTS["headways"](route_headways(list(network.trips.values()), service_ids=weekday)),
        "2_busiest": CHARTS["busiest"](busiest_stops(network, top=10)),
        "3_timespace": CHARTS["timespace"](frames, top_route, weekday=0, direction=0, max_trips=20),
        "4_heatmap": CHARTS["heatmap"](frames, center, travel_minutes=accessibility.minutes),
    }
    figures = {name: chart.build() for name, chart in charts.items()}
    figures["5_weekday_vs_weekend"] = plot_scenario_hourly_comparison(frames, weekday, weekend)
    figures["7_isochrones"] = accessibility.plot_isochrones()

    for name, fig in figures.items():
        path = out / f"{name}.png"
        fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
        plt.close(fig)
        print(f"збережено {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
