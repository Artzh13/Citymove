"""Головне вікно й точка запуску графічного інтерфейсу."""
import argparse
import sys
import tkinter as tk
from tkinter import ttk

from ..domain import Network, NetworkError, ScheduleError, hhmm_to_minutes, minutes_to_hhmm
from ..infra import Settings, logger, setup_logging
from ..service import CityMoveService
from .map_view import NetworkCanvas
from .panels import InfoPanel
from .simulation import Paused, Playing
from .style import HINT_TEXT, TRANSPORT_STYLES, WEEKDAY_NAMES


class CityMoveApp(tk.Tk):
    """Головне графічне вікно застосунку CityMove."""

    def __init__(self, network: Network | None = None, *, max_walk_m: float = 0,
                 walk_kmh: float = 4.5, transfer_penalty: float = 5.0,
                 service: CityMoveService | None = None) -> None:
        """
        Створює вікно з полотном, панелями керування й бічною панеллю.

        :param network: мережа для відображення (None — порожнє полотно).
        :param max_walk_m: найбільша відстань пішохідного переходу при пошуку шляху.
        :param walk_kmh: швидкість ходьби, км/год.
        :param transfer_penalty: штраф за пересадку у хвилинах.
        """
        super().__init__()
        self.title("CityMove — Карта міської транспортної мережі")
        self.geometry("1050x720")
        self.minsize(750, 480)

        # Контейнер для полотна та бічної панелі деталей
        main_container = ttk.Frame(self)
        self.canvas = NetworkCanvas(main_container, network=network, max_walk_m=max_walk_m,
                                    walk_kmh=walk_kmh, transfer_penalty=transfer_penalty,
                                    service=service)

        self._create_toolbar()
        self._create_animation_bar()

        # Підписка інтерфейсу на події годинника симуляції
        self.canvas.clock.subscribe("tick", self._on_sim_time_change)
        self.canvas.clock.subscribe("state", self._on_animation_state_change)

        main_container.pack(fill=tk.BOTH, expand=True)

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._create_side_panel(main_container)
        self._create_statusbar()
        self.info_panel = InfoPanel(self.canvas, self.info_text, self.status)
        self.canvas.on_stop_hover = self.info_panel._on_stop_hover
        self.canvas.state.subscribe("selection", self.info_panel.show_selection)
        self.canvas.state.subscribe("journey", self.info_panel.show_journey)
        self.info_panel._show_default_status()

    def _create_toolbar(self) -> None:
        toolbar = ttk.Frame(self, padding=6)
        toolbar.pack(side=tk.TOP, fill=tk.X)

        # Навігаційні кнопки
        btn_in = ttk.Button(toolbar, text="➕ Збільшити", command=self.canvas.zoom_in)
        btn_in.pack(side=tk.LEFT, padx=2)

        btn_out = ttk.Button(toolbar, text="➖ Зменшити", command=self.canvas.zoom_out)
        btn_out.pack(side=tk.LEFT, padx=2)

        btn_center = ttk.Button(toolbar, text="🎯 Центр міста", command=self.canvas.focus_center)
        btn_center.pack(side=tk.LEFT, padx=4)

        btn_reset = ttk.Button(toolbar, text="⌂ Вся мережа", command=self.canvas.reset_view)
        btn_reset.pack(side=tk.LEFT, padx=2)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)

        # Фільтри видів транспорту
        self._filter_vars: dict[str, tk.BooleanVar] = {}
        transport_icons = {"Трамвай": "🚋 Трамваї", "Тролейбус": "🚎 Тролейбуси",
                           "Автобус": "🚌 Автобуси"}

        for t_name, label in transport_icons.items():
            var = tk.BooleanVar(value=True)
            self._filter_vars[t_name] = var
            cb = ttk.Checkbutton(toolbar, text=label, variable=var, command=self._apply_filters)
            cb.pack(side=tk.LEFT, padx=4)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)

        # Підписи зупинок
        self._labels_var = tk.BooleanVar(value=self.canvas.show_labels)
        btn_labels = ttk.Checkbutton(
            toolbar,
            text="🏷️ Підписи",
            variable=self._labels_var,
            command=lambda: self.canvas.toggle_labels(self._labels_var.get()),
        )
        btn_labels.pack(side=tk.LEFT, padx=4)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)

        # Час відправлення та скидання вибраного шляху
        ttk.Label(toolbar, text="Час відправлення:").pack(side=tk.LEFT, padx=(0, 2))
        self._time_var = tk.StringVar(value="08:00")
        time_entry = ttk.Entry(toolbar, textvariable=self._time_var, width=6)
        time_entry.pack(side=tk.LEFT, padx=2)
        time_entry.bind("<Return>", lambda _e: self._apply_time())

        btn_clear_route = ttk.Button(toolbar, text="✖ Скинути шлях",
                                     command=self.canvas.clear_route)
        btn_clear_route.pack(side=tk.LEFT, padx=4)

    def _create_animation_bar(self) -> None:
        """Створює панель керування анімацією руху транспорту (Пуск/Пауза, швидкість, час)."""
        anim_bar = ttk.Frame(self, padding=(6, 0, 6, 6))
        anim_bar.pack(side=tk.TOP, fill=tk.X)

        self.btn_play_pause = ttk.Button(
            anim_bar,
            text="▶ Пуск",
            command=self._toggle_animation,
            width=11,
        )
        self.btn_play_pause.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(anim_bar, text="Швидкість симуляції:").pack(side=tk.LEFT, padx=(0, 4))
        self._speed_var = tk.DoubleVar(value=self.canvas.animation_speed)
        self.speed_scale = tk.Scale(
            anim_bar,
            from_=0.5,
            to=20.0,
            resolution=0.5,
            orient=tk.HORIZONTAL,
            variable=self._speed_var,
            command=self._on_speed_change,
            length=160,
            showvalue=False,
        )
        self.speed_scale.pack(side=tk.LEFT, padx=(0, 6))

        self._speed_label = ttk.Label(anim_bar, text=f"{self.canvas.animation_speed:.1f} хв/с",
                                      width=9)
        self._speed_label.pack(side=tk.LEFT, padx=(0, 12))

        self._sim_time_label = ttk.Label(
            anim_bar,
            text=f"🕒 {minutes_to_hhmm(self.canvas.sim_time)}",
            font=("TkDefaultFont", 10, "bold"),
        )
        self._sim_time_label.pack(side=tk.LEFT, padx=(0, 12))

        # День тижня: впливає і на рух транспорту, і на пошук шляху (календар рейсів)
        ttk.Label(anim_bar, text="День:").pack(side=tk.LEFT, padx=(0, 4))
        self._weekday_var = tk.StringVar(value=WEEKDAY_NAMES[self.canvas.weekday])
        self.weekday_box = ttk.Combobox(anim_bar, textvariable=self._weekday_var,
                                        values=WEEKDAY_NAMES, width=4, state="readonly")
        self.weekday_box.pack(side=tk.LEFT)
        self.weekday_box.bind("<<ComboboxSelected>>", lambda _e: self._on_weekday_change())

    def _on_weekday_change(self) -> None:
        """Застосовує вибраний у списку день тижня до симуляції та пошуку шляху."""
        self.canvas.set_weekday(WEEKDAY_NAMES.index(self._weekday_var.get()))

    def _toggle_animation(self) -> None:
        """Перемикає поточний стан годинника симуляції."""
        self.canvas.clock.toggle()

    def _on_animation_state_change(self, state: Paused | Playing) -> None:
        """
        Оновлює текст кнопки відповідно до стану симуляції.

        :param state: поточний стан годинника (Paused або Playing).
        """
        self.btn_play_pause.config(text=state.label)

    def _on_speed_change(self, value: str) -> None:
        """
        Змінює швидкість симуляції при переміщенні повзунка.

        :param value: вибране значення швидкості.
        """
        speed = max(0.5, float(value))
        self.canvas.set_animation_speed(speed)

        if hasattr(self, "_speed_label"):
            self._speed_label.config(text=f"{speed:.1f} хв/с")

    def _on_sim_time_change(self, sim_time: float) -> None:
        """
        Оновлює мітку годинника при отриманні події tick.

        :param sim_time: поточний час симуляції у хвилинах.
        """
        if hasattr(self, "_sim_time_label"):
            self._sim_time_label.config(
                text=f"🕒 {minutes_to_hhmm(sim_time)}"
            )
        # після опівночі симуляції день тижня змінюється — показуємо новий
        day_name = WEEKDAY_NAMES[self.canvas.weekday]
        if hasattr(self, "_weekday_var") and self._weekday_var.get() != day_name:
            self._weekday_var.set(day_name)

    def destroy(self) -> None:
        """
        Зупиняє симуляцію перед закриттям головного вікна.

        Скасовує запланований таймер для коректного
        завершення роботи програми.
        """
        self.canvas.pause_animation()
        super().destroy()

    def _apply_filters(self) -> None:
        """Передає активні фільтри транспорту на полотно."""
        active = {t for t, var in self._filter_vars.items() if var.get()}
        active.add("Метро")
        self.canvas.set_transport_filter(active)

    def _create_side_panel(self, parent: ttk.Frame) -> None:
        """Створює бічну панель із деталями вибраної зупинки та легендою."""
        self.side_panel = ttk.Frame(parent, width=240, padding=10)
        self.side_panel.pack(side=tk.RIGHT, fill=tk.Y)

        title = ttk.Label(self.side_panel, text="Деталі зупинки / поїздки",
                          font=("TkDefaultFont", 11, "bold"))
        title.pack(anchor=tk.W, pady=(0, 6))

        self.info_text = tk.Text(
            self.side_panel,
            width=28,
            height=12,
            wrap=tk.WORD,
            font=("TkDefaultFont", 9),
            relief=tk.FLAT,
            bg="#f1f5f9",
            fg="#0f172a",
            padx=8,
            pady=8,
        )
        self.info_text.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        self.info_text.insert(tk.END, HINT_TEXT)
        self.info_text.config(state=tk.DISABLED)

        # Легенда
        legend_frame = ttk.LabelFrame(self.side_panel, text="Легенда транспорту", padding=8)
        legend_frame.pack(fill=tk.X, side=tk.BOTTOM)

        for name, style in TRANSPORT_STYLES.items():
            row = ttk.Frame(legend_frame)
            row.pack(fill=tk.X, pady=2)
            color_box = tk.Canvas(row, width=16, height=12, bg=style["color"], highlightthickness=0)
            color_box.pack(side=tk.LEFT, padx=(0, 6))
            ttk.Label(row, text=name, font=("TkDefaultFont", 9)).pack(side=tk.LEFT)

    def _create_statusbar(self) -> None:
        self.status = ttk.Label(
            self,
            text="",
            relief=tk.SUNKEN,
            anchor=tk.W,
            padding=4,
        )
        self.status.pack(side=tk.BOTTOM, fill=tk.X)




    def _apply_time(self) -> None:
        """Застосовує час з поля «Час відправлення» (HH:MM) до пошуку шляху й симуляції."""
        try:
            minutes = float(hhmm_to_minutes(self._time_var.get().strip()))
        except ScheduleError:
            self.status.config(text="Помилка: введіть час у форматі HH:MM (наприклад, 08:00)")
            return
        self.canvas.departure_time = minutes
        self.canvas.set_sim_time(minutes)

        if self.canvas.origin_stop_id and self.canvas.destination_stop_id:
            self.canvas.find_route(self.canvas.origin_stop_id, self.canvas.destination_stop_id)



MainWindow = CityMoveApp


def create_window(network: Network | CityMoveService | None = None,
                  settings: Settings | None = None) -> CityMoveApp:
    """
    Створює головне вікно з параметрами пошуку з Settings (штраф, ходьба пішки).

    :param network: мережа для відображення.
    :param settings: налаштування; None — прочитати config.json.
    """
    service = network if isinstance(network, CityMoveService) else None
    settings = service.settings if service is not None else (settings or Settings.load())
    return CityMoveApp(network=service.network if service is not None else network,
                       max_walk_m=float(settings.max_walking_distance_m),
                       walk_kmh=float(settings.walking_speed_kmh),
                       transfer_penalty=float(settings.transfer_penalty_min),
                       service=service)


def run_gui(network: Network | CityMoveService | None = None,
            settings: Settings | None = None) -> None:
    """Запускає головне вікно графічного інтерфейсу й цикл обробки подій tkinter."""
    create_window(network, settings).mainloop()


def main(argv: list[str] | None = None) -> int:
    """
    Точка входу ``python -m src.citymove.ui [--feed ШЛЯХ]`` (Composition Root).

    Створює Settings, налаштовує журнал, завантажує фід і відкриває вікно.
    Повертає 0 після закриття вікна або 1, якщо фід не вдалося завантажити.
    """
    settings = Settings.load()
    parser = argparse.ArgumentParser(prog="python -m src.citymove.ui",
                                     description="Графічний інтерфейс CityMove")
    parser.add_argument("--feed", default=str(settings.feed_path),
                        help="папка або .zip з GTFS-фідом (за замовчуванням із config.json)")
    args = parser.parse_args(argv)

    setup_logging(settings.log_level)
    try:
        service = CityMoveService.from_feed(args.feed, settings)
    except (NetworkError, OSError, ValueError) as exc:
        logger.error("Не вдалося завантажити фід %s: %s", args.feed, exc)
        print(f"Помилка: {exc}", file=sys.stderr)
        return 1
    run_gui(service, settings)
    return 0
