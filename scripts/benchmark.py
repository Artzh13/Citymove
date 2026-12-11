"""Запуск замірів для Демо 2 через python -m scripts.benchmark."""

import csv
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory

import matplotlib
import matplotlib.pyplot as plt

from src.citymove.analytics import add_legend, new_axes
from src.citymove.core.benchmark import BenchmarkRow, run_benchmark
from src.citymove.dataio import RadialRingBuilder

ROOT = Path(__file__).resolve().parents[1]
SIZES = (100, 1000, 5000)


def save_results(rows: list[BenchmarkRow], output: Path) -> None:
    """Записує заміри в CSV і будує графік з логарифмічною віссю часу."""
    if not rows:
        raise ValueError("Немає результатів для збереження.")
    images = output / "img"
    images.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as staging:
        draft = Path(staging)
        staged_csv = draft / "benchmark.csv"
        with staged_csv.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=("stops", "algorithm", "seconds", "same"))
            writer.writeheader()
            writer.writerows(rows)

        staged_plot = draft / "6_benchmark.png"
        _save_chart(rows, staged_plot)
        plot = images / staged_plot.name
        previous_plot = draft / "previous.png"
        if plot.is_file():
            copy2(plot, previous_plot)
        staged_plot.replace(plot)
        try:
            staged_csv.replace(output / staged_csv.name)
        except OSError:
            if previous_plot.exists():
                previous_plot.replace(plot)
            else:
                plot.unlink()
            raise


def _save_chart(rows: list[BenchmarkRow], path: Path) -> None:
    fig, ax = new_axes("Швидкість алгоритмів пошуку шляхів", "Кількість зупинок", "Час, с")
    try:
        sizes = sorted({row["stops"] for row in rows})
        for algorithm in dict.fromkeys(row["algorithm"] for row in rows):
            series = sorted((row["stops"], row["seconds"]) for row in rows
                            if row["algorithm"] == algorithm)
            x, y = zip(*series)
            ax.plot(x, y, marker="o", label=algorithm)
        ax.set(xscale="log", yscale="log")
        ax.set_xticks(sizes, [f"{size:,}".replace(",", " ") for size in sizes])
        add_legend(ax)
        fig.tight_layout()
        fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
    finally:
        plt.close(fig)


def main() -> int:
    """Запускає заміри на 100, 1 000 і 5 000 зупинках та зберігає результати."""
    matplotlib.use("Agg")
    rows: list[BenchmarkRow] = []
    for size in SIZES:
        print(f"Мережа на {size} зупинок…", flush=True)
        network = RadialRingBuilder().stops(size).headway(60).build()
        result = run_benchmark({size: network})
        rows.extend(result)
        for row in result:
            print(f'{row["algorithm"]}: {row["seconds"]:.6f} с, same={row["same"]}', flush=True)
    save_results(rows, ROOT / "docs")
    return 0 if all(row["same"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
