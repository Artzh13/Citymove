"""Зберігає запуск консольної верифікації через python -m src.citymove.core."""

from . import format_benchmark_report


if __name__ == "__main__":
    print(format_benchmark_report())
