"""Звіт із перевірками ядра для першого демо."""

from src.citymove.core import find_journey
from src.citymove.domain import Network
from tests.factories import generate_transfer_benchmark_network, verify_synthetic_network


def format_benchmark_report(network: Network | None = None) -> str:
    """Генерує текстовий підсумковий звіт верифікації ядра Дейкстри для Демонстрації 1."""
    bench_results = verify_synthetic_network()
    t_net = generate_transfer_benchmark_network()

    j_cheap = find_journey(t_net, "A", "D", 600.0, penalty=0.0)
    j_penalized = find_journey(t_net, "A", "D", 600.0, penalty=15.0)

    lines = [
        "=" * 60,
        "   МІСТОРУХ — РЕЗУЛЬТАТИ ВЕРИФІКАЦІЇ ЯДРА (ДЕМО 1)",
        "=" * 60,
        "1. Базова синтетична мережа (Radial-Ring):",
    ]
    for check_name, status in bench_results.items():
        mark = "[OK]" if status else "[FAIL]"
        lines.append(f"   - {check_name:<22}: {mark}")

    lines.extend([
        "-" * 60,
        "2. Тест чутливості до штрафу за пересадку (A -> D):",
        f"   - Без штрафу (penalty=0.0) : час={j_cheap.arrival:.1f} хв, вартість={j_cheap.cost:.1f}, пересадок={j_cheap.transfers}",
        f"   - Зі штрафом (penalty=15.0): час={j_penalized.arrival:.1f} хв, вартість={j_penalized.cost:.1f}, пересадок={j_penalized.transfers}",
        f"   - Перемикання маршруту      : {'[OK] успішно' if j_cheap.transfers == 1 and j_penalized.transfers == 0 else '[FAIL]'}",
        "=" * 60,
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    print(format_benchmark_report())
