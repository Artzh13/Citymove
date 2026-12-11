# Проєкт CityMove

Симулятор та аналізатор міської транспортної мережі.

## Склад команди 

1. Жидик Артем
2. Мельникович Ігор
3. Чайківський Захар
4. Лагута Олександра
5. Дрижирук Альона

## Інструкція із запуску

Потрібен Python 3.11 або новіший. Створіть віртуальне середовище з кореня проєкту.

### Windows PowerShell

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\venv\Scripts\python.exe -m src.citymove.ui
```

### macOS і Linux

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m src.citymove.ui
```

Файл `requirements-dev.txt` потрібен для Jupyter. На Windows у командах нижче використовуйте
`.\venv\Scripts\python.exe` замість `python`, якщо середовище не активоване.

На Linux модуль tkinter встановлюється окремо: `sudo apt install python3-tk` (на Windows і macOS він входить до складу Python з python.org).

## Запуск однією командою

Усі команди виконуються з кореня репозиторію (імпорти мають вигляд `src.citymove...`, `PYTHONPATH` не потрібен).

| Що | Команда |
|---|---|
| Графічний інтерфейс (карта, маршрут кліком, анімація) | `python -m src.citymove.ui` |
| GUI з іншим фідом (папка або zip) | `python -m src.citymove.ui --feed data/gtfs_kyiv.zip` або `python -m src.citymove.cli gui --feed data/gtfs_kyiv.zip` |
| Найшвидший маршрут | `python -m src.citymove.cli route --from 1_4403 --to 3_11644 --time 08:00 --walk` |
| Статистика фіда | `python -m src.citymove.cli stats --top 10` |
| Карта мережі у PNG | `python -m src.citymove.cli draw --out map.png` |
| Експорт мережі | `python -m src.citymove.cli export --fmt json --out network.json` (`--fmt csv` — папка GTFS) |
| Наскрізний сценарій Демо 1 | `python scripts/e2e_demo.py` |
| Бенчмарк Флойд–Воршелл vs Дейкстра (≈ 2 хв) | `python -m scripts.benchmark` |

У GUI: клік по зупинці — перелік її маршрутів; клік по другій зупинці — найшвидший шлях (пішохідні ділянки пунктиром) і деталі поїздки в бічній панелі; кнопка «▶ Пуск», повзунок швидкості та список «День» керують анімацією руху за розкладом.

Зупинку можна задати назвою або `stop_id` (якщо однакову назву мають кілька зупинок, береться перша, а в консоль виводиться попередження зі списком ID). `route --walk` дозволяє пішохідні переходи між близькими зупинками. Для київського фіда це потрібно: кожна зупинка обслуговує один маршрут, тому без переходів шлях з пересадкою не знайдеться. GUI переходи використовує завжди.

## Тести

| Що | Команда |
|---|---|
| Усі модульні тести | `python run_tests.py` або `python -m unittest discover -s tests` |
| + наскрізний сценарій | `python run_tests.py --e2e` |
| + виконання ноутбука (Run All) | `python run_tests.py --notebook` |

Тести GUI запускаються без показу вікна; якщо tkinter не встановлено, вони пропускаються.

## Ноутбук

`notebooks/report.ipynb` містить порівняння понеділка й неділі, сценарій «до/після»,
чотири типи графіків, ізохрони 15/30/45 хв і збережені заміри алгоритмів.
Відкрийте звіт командою `python -m notebook notebooks/report.ipynb` і виконайте Run All.
Графіки для слайдів можна оновити командою `python -m scripts.export_charts`.

## Конфігурація (`config.json`)

| Ключ | Значення | За замовчуванням |
|---|---|---|
| `transfer_penalty_min` | штраф за пересадку, хв | 5 |
| `walking_speed_kmh` | швидкість ходьби, км/год | 4.5 |
| `max_walking_distance_m` | найдовший пішохідний перехід, м | 800 |
| `default_feed_path` | фід за замовчуванням (папка або .zip) | `data/gtfs_static` |
| `log_level` | рівень запису в `citymove.log` | `INFO` |
| `center` | центр міста `[широта, довгота]` | `[50.4501, 30.5234]` |

Відсутній або битий `config.json` не ламає запуск: використовуються значення за замовчуванням, а попередження пишеться в журнал. Журнал `citymove.log` створюється в корені репозиторію лише під час запуску CLI або GUI, у консоль виводяться тільки попередження й помилки.

## Документація

- `docs/spec.md` — контракт модулів (версія 2);
- `docs/sprint2_plan.md` — план Спринту 2;
- `docs/HANDOVER-A … E.txt` — журнали передачі ролей.
