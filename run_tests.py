"""
Автоматичний прогін усіх тестів CityMove (працює на Windows, macOS і Linux).

    python run_tests.py          # усі тести з папки tests/
    python run_tests.py -v       # з детальним виводом
    python run_tests.py --e2e    # + наскрізний сценарій scripts/e2e_demo.py
    python run_tests.py --notebook  # + виконання notebooks/report.ipynb через nbconvert (Run All)

Код завершення 0 означає «зелений стан» проєкту.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NOTEBOOK = ROOT / "notebooks" / "report.ipynb"


def nbconvert_available() -> bool:
    """Чи є в системі `jupyter nbconvert`."""
    jupyter = shutil.which("jupyter")
    return jupyter is not None and subprocess.run([jupyter, "nbconvert", "--version"],
                                                  capture_output=True).returncode == 0


def run_notebook(notebook: Path = NOTEBOOK) -> bool:
    """Виконує всі клітинки ноутбука (Run All) у тимчасову папку; без nbconvert — пропуск."""
    if not nbconvert_available():
        print(f"nbconvert не знайдено - пропускаю запуск {notebook.name}")
        return True
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [shutil.which("jupyter"), "nbconvert", "--to", "notebook", "--execute", str(notebook),
               "--output-dir", tmp]
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                errors="replace")
    if result.returncode != 0:
        print(result.stderr[-2000:])  # хвіст трейсбеку клітинки, що впала
    return result.returncode == 0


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
        e2e = subprocess.run([sys.executable, str(ROOT / "scripts" / "e2e_demo.py")])
        ok = e2e.returncode == 0 and ok

    if args.notebook:
        nb_ok = run_notebook()
        print(f"Ноутбук {NOTEBOOK.name}: {'OK' if nb_ok else 'ПОМИЛКА'}")
        ok = nb_ok and ok

    print("\nЗЕЛЕНИЙ СТАН" if ok else "\nЄ ПОМИЛКИ")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
