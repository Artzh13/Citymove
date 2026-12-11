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
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.citymove.analytics import (CHARTS, NetworkFrames, busiest_stops, plot_scenario_hourly_comparison,
                                    route_headways)
from src.citymove.dataio import load_network


def main() -> int:
    parser = argparse.ArgumentParser(description="Експорт графіків CityMove у PNG")
    parser.add_argument("--feed", default=str(ROOT / "data" / "gtfs_static"), help="папка GTFS-фіду")
    parser.add_argument("--out", default=str(ROOT / "docs" / "img"), help="куди зберегти PNG")
    args = parser.parse_args()

    feed, out = Path(args.feed), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    network = load_network(feed)
    frames = NetworkFrames(network)

    # будні й вихідні — як у report.ipynb
    calendar = pd.read_csv(feed / "calendar.txt", dtype={"service_id": str})
    weekday = set(calendar.loc[calendar["monday"] == 1, "service_id"])
    weekend = set(calendar.loc[(calendar["saturday"] == 1) | (calendar["sunday"] == 1), "service_id"])
    top_route = frames.trips["route_id"].value_counts().idxmax()
    center = max(network.edges, key=lambda sid: len(network.edges[sid]))

    charts = {
        "1_headways": CHARTS["headways"](route_headways(list(network.trips.values()), service_ids=weekday)),
        "2_busiest": CHARTS["busiest"](busiest_stops(network, top=10)),
        "3_timespace": CHARTS["timespace"](frames, top_route, service_ids=weekday, max_trips=20),
        "4_heatmap": CHARTS["heatmap"](frames, center, time_0=480.0, penalty=5.0),
    }
    figures = {name: chart.build() for name, chart in charts.items()}
    figures["5_weekday_vs_weekend"] = plot_scenario_hourly_comparison(frames, weekday, weekend)

    for name, fig in figures.items():
        path = out / f"{name}.png"
        fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
        plt.close(fig)
        print(f"збережено {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
