"""
Автоматичний прогін усіх тестів CityMove (працює на Windows, macOS і Linux).

    python run_tests.py          # усі тести з папки tests/
    python run_tests.py -v       # з детальним виводом
    python run_tests.py --e2e    # + наскрізний сценарій scripts/e2e_demo.py
    python run_tests.py --notebook  # + виконання notebooks/report.ipynb через nbconvert (Run All)

Код завершення 0 означає «зелений стан» проєкту.
"""
import argparse
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NOTEBOOK = ROOT / "notebooks" / "report.ipynb"


def nbconvert_available() -> bool:
    """Чи встановлено nbconvert і ядро Python у поточному середовищі."""
    return all(importlib.util.find_spec(name) is not None for name in ("nbconvert", "ipykernel"))


def run_notebook(notebook: Path = NOTEBOOK) -> bool:
    """Виконує всі клітинки ноутбука (Run All) у тимчасову папку; без nbconvert — пропуск."""
    if not nbconvert_available():
        print(f"nbconvert не знайдено - пропускаю запуск {notebook.name}")
        return True
    for _ in range(2):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_dir = Path(tmp) / "runtime"
            runtime_dir.mkdir()
            env = {**os.environ, "JUPYTER_RUNTIME_DIR": str(runtime_dir),
                   "JUPYTER_PREFER_ENV_PATH": "1"}
            cmd = [sys.executable, "-m", "nbconvert", "--to", "notebook", "--execute",
                   str(notebook), "--ExecutePreprocessor.timeout=180", "--output-dir", tmp]
            result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", env=env)
        if result.returncode == 0:
            return True
        if "Kernel didn't respond" not in result.stderr:
            break
    print(result.stderr[-4000:])
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Прогін тестів CityMove")
    parser.add_argument("-v", "--verbose", action="store_true", help="детальний вивід unittest")
    parser.add_argument("--e2e", action="store_true", help="також запустити наскрізний сценарій")
    parser.add_argument("--notebook", action="store_true",
                        help="також виконати notebooks/report.ipynb")
    args = parser.parse_args()

    # логування не вимикаємо: infra.py нічого не виводить, доки точка входу не викличе
    # setup_logging(), а тести декораторів перевіряють записи через assertLogs
    os.chdir(ROOT)
    # єдиний стиль імпорту — `from src.citymove...`; варіант `citymove...` (через PYTHONPATH=src)
    # завантажив би ДРУГУ копію модулів, і класи/винятки з них не були б рівні між собою
    sys.path.insert(0, str(ROOT))

    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(verbosity=2 if args.verbose else 1).run(suite)
    ok = result.wasSuccessful()

    if args.e2e:
        e2e = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "scripts" / "e2e_demo.py")])
        ok = e2e.returncode == 0 and ok

    if args.notebook and nbconvert_available():
        nb_ok = run_notebook()
        print(f"Ноутбук {NOTEBOOK.name}: {'OK' if nb_ok else 'ПОМИЛКА'}")
        ok = nb_ok and ok
    elif args.notebook:
        print(f"Ноутбук {NOTEBOOK.name}: пропущено (потрібен requirements-dev.txt)")

    print("\nЗЕЛЕНИЙ СТАН" if ok else "\nЄ ПОМИЛКИ")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
