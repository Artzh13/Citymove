"""
Генератор PDF-звіту для Лагути Олександри — Спринт 1, проєкт CityMove.
Використовує лише стандартну бібліотеку Python (без сторонніх залежностей).
"""

import struct
import zlib
import time
import os
import sys

# ---------------------------------------------------------------------------
# Мінімальний PDF-рушій
# ---------------------------------------------------------------------------

class PDFWriter:
    def __init__(self):
        self._objects = []   # список (bytes | None) — 0-indexed, None = не використано
        self._offsets = []
        self._buf = b"%PDF-1.4\n"

    # --- low-level helpers ---

    def _add_obj(self, content: bytes) -> int:
        """Зберігає об'єкт і повертає його 1-based номер."""
        num = len(self._objects) + 1
        self._objects.append(content)
        return num

    @staticmethod
    def _str(s: str) -> bytes:
        """Кодує рядок у Latin-1-сумісний PDF-рядок (для ASCII)."""
        return s.encode("latin-1", errors="replace")

    # --- шрифти (вбудовані, не потребують embed) ---

    def _add_font(self, basefont="Helvetica") -> int:
        obj = (
            b"<< /Type /Font /Subtype /Type1 "
            + b"/BaseFont /" + basefont.encode() + b" "
            + b"/Encoding /WinAnsiEncoding >>"
        )
        return self._add_obj(obj)

    # --- зображення-прямокутник як PDF XObject (для декоративних блоків) ---

    def _add_rect_xobj(self, w: float, h: float,
                       r: float, g: float, b: float) -> int:
        stream = (
            f"{r:.3f} {g:.3f} {b:.3f} rg\n"
            f"0 0 {w:.1f} {h:.1f} re\n"
            "f\n"
        ).encode()
        obj = (
            b"<< /Type /XObject /Subtype /Form "
            + f"/BBox [0 0 {w:.1f} {h:.1f}] ".encode()
            + b"/Resources << >> "
            + f"/Length {len(stream)} ".encode()
            + b">>\n"
            b"stream\n" + stream + b"\nendstream"
        )
        return self._add_obj(obj)

    # --- контент-стрім ---

    def _build_page_stream(self, cmds: list[str]) -> bytes:
        text = "\n".join(cmds) + "\n"
        return text.encode("latin-1", errors="replace")

    def _add_stream(self, data: bytes) -> int:
        obj = (
            b"<< /Length " + str(len(data)).encode() + b" >>\n"
            b"stream\n" + data + b"\nendstream"
        )
        return self._add_obj(obj)

    # --- сторінки ---

    def build_pdf(self, pages_cmds: list[list[str]],
                  font_ids: dict,
                  page_w=595, page_h=842) -> bytes:
        """
        pages_cmds : список сторінок, кожна — список рядків PDF-команд
        font_ids   : {'F1': obj_num, 'F2': obj_num, ...}
        """
        # fonts resource dict
        fonts_dict = " ".join(
            f"/{k} {v} 0 R" for k, v in font_ids.items()
        )
        resources = (
            b"<< /Font << " + fonts_dict.encode() + b" >> >>"
        )

        # stream objects + page objects
        page_obj_ids = []
        for cmds in pages_cmds:
            data = self._build_page_stream(cmds)
            stream_id = self._add_stream(data)
            page_obj = (
                b"<< /Type /Page /Parent 2 0 R "
                + b"/MediaBox [0 0 " + f"{page_w} {page_h}".encode() + b"] "
                + b"/Contents " + str(stream_id).encode() + b" 0 R "
                + b"/Resources " + resources + b" >>"
            )
            page_obj_ids.append(self._add_obj(page_obj))

        # Pages dict — буде об'єкт №2 (додаємо-замінюємо)
        kids = " ".join(f"{i} 0 R" for i in page_obj_ids)
        pages_obj = (
            b"<< /Type /Pages /Count " + str(len(page_obj_ids)).encode()
            + b" /Kids [" + kids.encode() + b"] >>"
        )
        # Хак: вставляємо як об'єкт №2 (catalog — №1)
        # Реальна нумерація: будуємо catalog + pages потім
        catalog_obj = b"<< /Type /Catalog /Pages 2 0 R >>"

        # Перезбираємо всі об'єкти у правильному порядку
        all_objs = [catalog_obj, pages_obj] + self._objects

        out = b"%PDF-1.4\n"
        offsets = []
        for i, obj in enumerate(all_objs, 1):
            offsets.append(len(out))
            out += str(i).encode() + b" 0 obj\n" + obj + b"\nendobj\n"

        xref_offset = len(out)
        out += b"xref\n"
        out += f"0 {len(all_objs) + 1}\n".encode()
        out += b"0000000000 65535 f \n"
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode()

        out += b"trailer\n"
        out += (
            b"<< /Size " + str(len(all_objs) + 1).encode()
            + b" /Root 1 0 R >>\n"
        )
        out += b"startxref\n" + str(xref_offset).encode() + b"\n%%EOF\n"
        return out


# ---------------------------------------------------------------------------
# Утиліти для тексту в PDF
# ---------------------------------------------------------------------------

def esc(s: str) -> str:
    """Екранує дужки та зворотний слеш у PDF-рядку."""
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def latin(s: str) -> str:
    """Транслітерує кирилицю → латиницю для PDF Type1 шрифтів."""
    MAP = {
        'А':'A','Б':'B','В':'V','Г':'G','Д':'D','Е':'E','Є':'Ye','Ж':'Zh',
        'З':'Z','И':'I','І':'I','Ї':'Yi','Й':'Y','К':'K','Л':'L','М':'M',
        'Н':'N','О':'O','П':'P','Р':'R','С':'S','Т':'T','У':'U','Ф':'F',
        'Х':'Kh','Ц':'Ts','Ч':'Ch','Ш':'Sh','Щ':'Shch','Ю':'Yu','Я':'Ya',
        'а':'a','б':'b','в':'v','г':'g','д':'d','е':'e','є':'ye','ж':'zh',
        'з':'z','и':'i','і':'i','ї':'yi','й':'y','к':'k','л':'l','м':'m',
        'н':'n','о':'o','п':'p','р':'r','с':'s','т':'t','у':'u','ф':'f',
        'х':'kh','ц':'ts','ч':'ch','ш':'sh','щ':'shch','ю':'yu','я':'ya',
        'ь':"'",'ъ':'"','Ь':"'",'Ъ':'"',
    }
    return "".join(MAP.get(c, c) for c in s)


# ---------------------------------------------------------------------------
# Побудова сторінок
# ---------------------------------------------------------------------------

# Кольори (RGB 0-1)
BLUE   = (0.133, 0.267, 0.600)   # #224499 — корпоративний
LBLUE  = (0.851, 0.914, 0.976)   # світло-синій
TEAL   = (0.000, 0.502, 0.502)   # заголовки секцій
GRAY   = (0.35, 0.35, 0.35)
LGRAY  = (0.93, 0.93, 0.93)
WHITE  = (1, 1, 1)
BLACK  = (0, 0, 0)
ACCENT = (0.0, 0.60, 0.40)       # зелений акцент


def rgb_cmd(r, g, b, stroke=False) -> str:
    op = "RG" if stroke else "rg"
    return f"{r:.3f} {g:.3f} {b:.3f} {op}"


def rect_filled(x, y, w, h, r, g, b) -> list[str]:
    return [
        rgb_cmd(r, g, b),
        f"{x:.1f} {y:.1f} {w:.1f} {h:.1f} re f",
    ]


def text_line(x, y, text, font="F1", size=11, r=0, g=0, b=0) -> list[str]:
    t = esc(latin(text))
    return [
        f"BT",
        f"/{font} {size} Tf",
        rgb_cmd(r, g, b),
        f"{x:.1f} {y:.1f} Td",
        f"({t}) Tj",
        "ET",
    ]


def wrapped_text(x, y, text, font="F1", size=10,
                 max_width=480, line_height=14,
                 r=0, g=0, b=0) -> tuple[list[str], float]:
    """Розбиває текст на рядки за max_width символів (приблизно)."""
    chars_per_line = int(max_width / (size * 0.52))
    words = latin(text).split()
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if len(test) <= chars_per_line:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    cmds = []
    cy = y
    for line in lines:
        cmds += text_line(x, cy, line, font, size, r, g, b)
        cy -= line_height
    return cmds, cy


def section_header(x, y, title, page_w=595) -> tuple[list[str], float]:
    """Секційний заголовок з підкресленням."""
    cmds = []
    # горизонтальна лінія
    cmds += [
        f"{TEAL[0]:.3f} {TEAL[1]:.3f} {TEAL[2]:.3f} RG",
        "1.5 w",
        f"{x:.1f} {y - 2:.1f} m {page_w - 40:.1f} {y - 2:.1f} l S",
        "0.5 w",
    ]
    cmds += text_line(x, y, title, "F2", 13, *TEAL)
    return cmds, y - 22


def bullet(x, y, text, font="F1", size=10) -> tuple[list[str], float]:
    """Один рядок-пункт з крапкою."""
    cmds = text_line(x, y, "• " + text, font, size, *GRAY)
    return cmds, y - 14


def code_block(x, y, lines_text: list[str], page_w=595) -> tuple[list[str], float]:
    """Сірий блок з моноширинним текстом."""
    block_h = len(lines_text) * 13 + 10
    cmds = rect_filled(x - 4, y - block_h + 4, page_w - x - 36, block_h, *LGRAY)
    cy = y
    for line in lines_text:
        cmds += text_line(x + 2, cy, line, "F3", 9, *GRAY)
        cy -= 13
    return cmds, cy - 6


# ---------------------------------------------------------------------------
# Сторінка 1 — Обкладинка
# ---------------------------------------------------------------------------

def page_cover(page_w=595, page_h=842) -> list[str]:
    cmds = []

    # Верхня синя смуга
    cmds += rect_filled(0, page_h - 200, page_w, 200, *BLUE)

    # Заголовок
    cmds += text_line(40, page_h - 80,  "CityMove — Sprint 1 Report", "F2", 26, *WHITE)
    cmds += text_line(40, page_h - 108, "Laquta Oleksandra", "F1", 16, *LBLUE)
    cmds += text_line(40, page_h - 128, "Roles: D (week 1) | E (week 2) | A (week 3) | B (week 4)", "F1", 11, *LBLUE)

    # Декоративна бокова смуга
    cmds += rect_filled(0, 0, 8, page_h - 200, *TEAL)

    # Дата
    today = time.strftime("%d.%m.%Y")
    cmds += text_line(40, page_h - 165, f"Kyiv | {today}", "F1", 11, *WHITE)

    # Секція «Про проєкт»
    y = page_h - 245
    cmds += text_line(40, y, "Pro proekt", "F2", 14, *BLUE)
    y -= 6
    cmds, y = wrapped_text(40, y - 8,
        "CityMove — symulator ta analizator mis'koi transportnoi merezhi "
        "na osnovi standartnoho formatu GTFS (General Transit Feed Specification). "
        "Proekt buduietsia v komandnomu rezhymi iz shchotyzhnevoiu rotatsieiu rolei "
        "i vykorystovuie realni dani Kyivpastransu: 1 492 zupynky, 162 marshruty, "
        "24 393 reisy ta ponad 100 000 ryadkiv rozkladu.",
        size=10, r=GRAY[0], g=GRAY[1], b=GRAY[2])
    y -= 6

    # Склад команди
    cmds += text_line(40, y, "Sklad komandy", "F2", 14, *BLUE)
    y -= 20
    team = [
        "Zhudyk Artem",
        "Mel'nykovych Ihor",
        "Chaikivs'kyi Zakhar",
        "Laquta Oleksandra",
        "Dryzhyruk Al'ona",
    ]
    for name in team:
        c, y = bullet(60, y, name, size=10)
        cmds += c

    y -= 10
    cmds += text_line(40, y, "Arkhitektura moduliv", "F2", 14, *BLUE)
    y -= 20
    modules = [
        "domain.py    — ob'iektna model' (Stop, Route, Trip, Network, vyniatky)",
        "dataio.py    — parsynh GTFS, validatsiia, binarnyi kesh",
        "core.py      — alhorytm Deikstry, metryki merezhi",
        "analytics.py — tekstovi tablytsi, grafiky",
        "cli.py       — konsol'ni komandy route / stats / draw",
        "infra.py     — lohuvannia, dekoratory @timed @log_call @memoize",
    ]
    for m in modules:
        c, y = bullet(60, y, m, size=10)
        cmds += c

    # Нижня смуга
    cmds += rect_filled(0, 0, page_w, 30, *BLUE)
    cmds += text_line(40, 10, "CityMove | Sprint 1 | Laquta O.", "F1", 9, *LBLUE)
    cmds += text_line(480, 10, "1 / 5", "F1", 9, *LBLUE)

    return cmds


# ---------------------------------------------------------------------------
# Сторінка 2 — Тиждень 1, Роль D
# ---------------------------------------------------------------------------

def page_week1(page_w=595, page_h=842) -> list[str]:
    cmds = []
    cmds += rect_filled(0, page_h - 55, page_w, 55, *BLUE)
    cmds += text_line(40, page_h - 30, "Tyzhden' 1 | Rol' D — Analityka (analytics.py)", "F2", 15, *WHITE)
    cmds += text_line(40, page_h - 48, "Funktsiia: bazovi tekstovi zvity dlia korystuvacha", "F1", 10, *LBLUE)

    y = page_h - 80
    c, y = section_header(40, y, "Shcho bulo zrobleno")
    cmds += c

    items = [
        "stop_info_table(stop, routes) — kartka zupynky: nazva, ID, koordynaty, marshruty",
        "print_stop_info(stop, routes) — drukuie kartku v terminal",
        "departure_board_table(stop_name, trips) — tablo vidpravlen': chas, marshrut, typ, kintseva",
        "print_departures_board(stop_name, trips) — drukuie tablo v terminal",
        "Napysano 5 iunittestiv, usi prokhodyat'",
    ]
    for item in items:
        c, y = bullet(55, y, item, size=10)
        cmds += c

    y -= 8
    c, y = section_header(40, y, "Kliuchovyi arkhitekturnyi ryshinnia")
    cmds += c

    cmds, y = wrapped_text(40, y,
        "Pater 'odna funktsiia heneruie ryadok (xxx_table), druha druokuie (print_xxx)'. "
        "Tse rozdilyaie chystu biznes-lohiku formatuvannia vid pobichnykh efektiv I/O. "
        "Dzherelo dannykh (tablo) mozhna testuvaty cherez zvychaine assertIn bez "
        "perekhoplennia sys.stdout.",
        size=10, r=GRAY[0], g=GRAY[1], b=GRAY[2])

    y -= 10
    c, y = section_header(40, y, "Pryklad roboty stop_info_table")
    cmds += c
    c, y = code_block(44, y, [
        ">>> stop = Stop('3_11022', 'k-tr Kadr', 50.4970, 30.4559)",
        ">>> print_stop_info(stop, ['32', '114'])",
        "=========================================================================",
        "                       INFORMATSIIA PRO ZUPYNKU",
        "=========================================================================",
        "| Nazva:              k-tr Kadr                                         |",
        "| ID:                 3_11022                                           |",
        "| Koordynaty:         50.4970, 30.4559                                  |",
        "| Marshruty:          32, 114                                           |",
        "=========================================================================",
    ])
    cmds += c

    y -= 8
    c, y = section_header(40, y, "Pryiom zdachi — StopNotFoundError")
    cmds += c
    cmds, y = wrapped_text(40, y,
        "Yakshcho peredana zupynka vidstutnia u reysakyh — departure_board_table "
        "kyidaie StopNotFoundError iz zrozumiloiu prychynoiu. "
        "Tse pershyi vypadok vykorystannia ierarkhi vynatkiv domenu v analitytstsi.",
        size=10, r=GRAY[0], g=GRAY[1], b=GRAY[2])

    cmds += rect_filled(0, 0, page_w, 30, *BLUE)
    cmds += text_line(40, 10, "CityMove | Sprint 1 | Laquta O.", "F1", 9, *LBLUE)
    cmds += text_line(480, 10, "2 / 5", "F1", 9, *LBLUE)
    return cmds


# ---------------------------------------------------------------------------
# Сторінка 3 — Тижні 2 і 3
# ---------------------------------------------------------------------------

def page_week23(page_w=595, page_h=842) -> list[str]:
    cmds = []
    cmds += rect_filled(0, page_h - 55, page_w, 55, *BLUE)
    cmds += text_line(40, page_h - 30, "Tyzhden' 2 | Rol' E — Infrastruktura (infra.py)", "F2", 15, *WHITE)
    cmds += text_line(40, page_h - 48, "Tyzhden' 3 | Rol' A — OOP-model' (domain.py)", "F1", 10, *LBLUE)

    # --- Тиждень 2 ---
    y = page_h - 80
    c, y = section_header(40, y, "Tyzhden' 2 — Lohuvannia ta dekoratory")
    cmds += c

    cmds, y = wrapped_text(40, y,
        "Realizovano tsentralizovane lohuvannia cherez setup_logging(): riven' INFO, "
        "podoiinyi potik — faiil citymove.log ta konsolь. Stvoreno 2 universalni dekoratory:",
        size=10, r=GRAY[0], g=GRAY[1], b=GRAY[2])
    y -= 4

    dec_items = [
        "@timed  — zaminiaie chas vykonannia cherez time.perf_counter(); lohue start/finish/error",
        "@log_call — protokoluie vkhidni arhunienty ta rezulьtat; pry zboyi — ERROR z traceback",
        "@memoize — kesuvannia rozrakhovannykh shliakhiv u pam'iati (Rol' C, tyzh.3 plan E)",
        "@wraps(func) — obov'iazkovyi: zberizhaie __name__ ta __doc__ orhinalнoi funktsii",
        "Napisano 4 iunit-testy na dekory (shthatna robota ta obrobka vynatkiv)",
    ]
    for item in dec_items:
        c, y = bullet(55, y, item, size=10)
        cmds += c

    y -= 6
    c, y = code_block(44, y, [
        "# Pryklad: @timed + @log_call na handle_stats",
        "@timed",
        "@log_call",
        "def handle_stats(args) -> int:",
        "    report = validate_feed(args.feed)",
        "    if not report.is_valid: return 1",
        "    metrics = TransportRouter(network).network_metrics()",
        "    print_feed_stats(network, metrics, args.top)",
        "    return 0",
    ])
    cmds += c

    y -= 6
    cmds += text_line(40, y, "Vyvid v terminali pid chas realnoi roboty:", "F1", 10, *TEAL)
    y -= 14
    c, y = code_block(44, y, [
        "[INFO] Pochatok vykonannia funktsii 'handle_route'",
        "[INFO] Vyklyk 'handle_route' z arh.: args=(Namespace(from='Vokzal', to='Park'...))",
        "[WARNING] Nazvi 'Vokzal' vidpovidaie 4 zupynok, obrano 1_4403: [...]",
        "[INFO] Poshuk shliakhu: 1_4403 -> 1_4406 o 06:00",
        "[INFO] Funktsiia 'handle_route' uspishno vykonana za 0.8946 sekund",
    ])
    cmds += c

    # --- Тиждень 3 ---
    y -= 4
    c, y = section_header(40, y, "Tyzhden' 3 — OOP: vyniatky ta validatsiia merezhi")
    cmds += c

    w3_items = [
        "Stvoreno ierarkhi vynatkiv: NetworkError > StopNotFoundError / RouteNotFoundError",
        "  / DisconnectedNetworkError / ScheduleError",
        "add_route(route): pereviriaye duplikaty ID ta naiavnist' usikh zupynok v merezhi",
        "add_trip(trip): pereviriaye duplikaty ta reiiestratsiu marshruta",
        "remove_node(stop_id): BFS-perevirka zviaznisti PERED vydatynniam",
        "Kaskadne vydatynia: zupynka -> reisy -> marshruty (bez 'vysiachykh posylan')",
        "Vidkat pry rozpadi: DisconnectedNetworkError + avtovidnovlennia z rezervnoi kopii",
        "Napisano 4 iunit-testy, usi zeleni",
    ]
    for item in w3_items:
        c, y = bullet(55, y, item, size=10)
        cmds += c

    cmds += rect_filled(0, 0, page_w, 30, *BLUE)
    cmds += text_line(40, 10, "CityMove | Sprint 1 | Laquta O.", "F1", 9, *LBLUE)
    cmds += text_line(480, 10, "3 / 5", "F1", 9, *LBLUE)
    return cmds


# ---------------------------------------------------------------------------
# Сторінка 4 — Тиждень 4
# ---------------------------------------------------------------------------

def page_week4(page_w=595, page_h=842) -> list[str]:
    cmds = []
    cmds += rect_filled(0, page_h - 55, page_w, 55, *BLUE)
    cmds += text_line(40, page_h - 30, "Tyzhden' 4 | Rol' B — Binarнyi kesh (dataio.py)", "F2", 15, *WHITE)
    cmds += text_line(40, page_h - 48, "Zadacha: optymizatsiia zavantazhennia dlia Demo 1", "F1", 10, *LBLUE)

    y = page_h - 80
    c, y = section_header(40, y, "Problema ta rishennia")
    cmds += c

    cmds, y = wrapped_text(40, y,
        "Real'nyi fid Kyivpastransu: 1 492 zupynky, 24 393 reisy, ponad 100 000 ryadkiv CSV. "
        "Povnyi parsynh zanymaie ~1.0-1.4 s — zanadto dlya zhvavoi demonstratsii. "
        "Rishennia: binary cache cherez modul' pickle.",
        size=10, r=GRAY[0], g=GRAY[1], b=GRAY[2])
    y -= 8

    c, y = section_header(40, y, "Realizatsiia: funktsii ta loghika")
    cmds += c

    func_items = [
        "is_cache_valid(folder, cache_file) — pereviryaie mtime usikh .txt failiv",
        "  Yakshcho bud'-yakyi fail zminyvsya pislya stvorennia .pkl — kesh zastarily",
        "save_network_cache(network, cache_file) — zberizhaie Network cherez pickle.dump",
        "load_network_cache(cache_file) — vidnovliuie Network cherez pickle.load",
        "load_network(..., use_cache=True) — holovnyi vkhid: fast path / slow path / fallback",
        "Fallback: pry poshkodzhenomu keshi — perekhopliuie vynatok, parsyt' CSV znogu",
        "Patamietnyi use_cache=False za zamovchuvanniam (ne zasmiichuie tempy testiv)",
    ]
    for item in func_items:
        c, y = bullet(55, y, item, size=10)
        cmds += c

    y -= 8
    # Блок результатів
    cmds += rect_filled(40, y - 65, page_w - 80, 68, *LBLUE)
    cmds += text_line(50, y - 8, "Rezul'taty optymizatsii (real'ni vymiry):", "F2", 11, *BLUE)
    cmds += text_line(60, y - 24, "Kholodnyi start (parsynh CSV + zapis' keshu): ~0.80 s", "F1", 10, *GRAY)
    cmds += text_line(60, y - 38, "Haryachyi start (zavantzahennia z .pkl):      ~0.04-0.07 s", "F1", 10, *GRAY)
    cmds += text_line(60, y - 52, "Pryskorennia: u 10-15 raziv!", "F2", 11, *TEAL)
    y -= 78

    c, y = section_header(40, y, "Skhema roboty (Fast Path / Slow Path)")
    cmds += c
    c, y = code_block(44, y, [
        "load_network(folder, use_cache=True)",
        "  |",
        "  +-- is_cache_valid(folder) == True?",
        "  |       YES --> pickle.load(.pkl)  [~0.05 s]  --> povernuty Network",
        "  |        NO --> parsynh CSV  [~1.0 s]",
        "  |              validate_feed + load_stops + trips + routes + build_network",
        "  |              --> pickle.dump(.pkl)  [~0.1 s]",
        "  |              --> povernuty Network",
        "  |",
        "  +-- Fallback: kesh poshkodzheno --> except --> parsynh CSV znogu",
    ])
    cmds += c

    y -= 8
    c, y = section_header(40, y, "4 iunittesty na kesh")
    cmds += c
    test_items = [
        "test_load_network_creates_cache — pry use_cache=True stvoruyetsia .network_cache.pkl",
        "test_load_network_reads_from_cache — pislya vydatynia CSV kesh vidnovliuie merezhu",
        "test_cache_invalidation_when_source_files_updated — novyi mtime -> pereparsynh",
        "test_corrupted_cache_fallback — poshkodzheny .pkl -> bezpechne vidnovlennia z CSV",
    ]
    for item in test_items:
        c, y = bullet(55, y, item, size=10)
        cmds += c

    y -= 8
    cmds, y = wrapped_text(40, y,
        "Takozh vyrisleno sumisnist' RouteNotFoundError: konstruktor teper prymaye "
        "yak paru (from_stop, to_stop) tak i ody ryadok-povidomlennia. "
        "Tse zabezpechylo obratnyu sumisisnist' iz Roliamy C ta B.",
        size=10, r=GRAY[0], g=GRAY[1], b=GRAY[2])

    cmds += rect_filled(0, 0, page_w, 30, *BLUE)
    cmds += text_line(40, 10, "CityMove | Sprint 1 | Laquta O.", "F1", 9, *LBLUE)
    cmds += text_line(480, 10, "4 / 5", "F1", 9, *LBLUE)
    return cmds


# ---------------------------------------------------------------------------
# Сторінка 5 — Підсумки, тести і план
# ---------------------------------------------------------------------------

def page_summary(page_w=595, page_h=842) -> list[str]:
    cmds = []
    cmds += rect_filled(0, page_h - 55, page_w, 55, *BLUE)
    cmds += text_line(40, page_h - 30, "Pidsumky Sprintu 1 | Plan na Sprint 2", "F2", 15, *WHITE)
    cmds += text_line(40, page_h - 48, "Zelenyi stan: 99 testiv, 4/4 krokiv e2e", "F1", 10, *LBLUE)

    y = page_h - 80
    c, y = section_header(40, y, "Zahalna statystyka testiv proektu")
    cmds += c

    stat_rows = [
        ("Modul'",              "Testiv", "Stan"),
        ("test_domain.py",      "  14",   "OK"),
        ("test_dataio.py",      "  14",   "OK"),
        ("test_core.py",        "  22",   "OK"),
        ("test_analytics.py",   "  12",   "OK"),
        ("test_cli.py",         "  37",   "OK"),
        ("RAZOM",               "  99",   "ZELENYI"),
    ]
    for i, (mod, cnt, state) in enumerate(stat_rows):
        row_y = y - i * 15
        if i == 0:
            cmds += rect_filled(40, row_y - 3, page_w - 80, 15, *TEAL)
            cmds += text_line(45, row_y, mod, "F2", 9, *WHITE)
            cmds += text_line(320, row_y, cnt, "F2", 9, *WHITE)
            cmds += text_line(420, row_y, state, "F2", 9, *WHITE)
        elif i == len(stat_rows) - 1:
            cmds += rect_filled(40, row_y - 3, page_w - 80, 15, *LBLUE)
            cmds += text_line(45, row_y, mod, "F2", 9, *BLUE)
            cmds += text_line(320, row_y, cnt, "F2", 9, *BLUE)
            cmds += text_line(420, row_y, state, "F2", 9, *ACCENT)
        else:
            bg = LGRAY if i % 2 == 0 else WHITE
            cmds += rect_filled(40, row_y - 3, page_w - 80, 15, *bg)
            cmds += text_line(45, row_y, mod, "F1", 9, *GRAY)
            cmds += text_line(320, row_y, cnt, "F1", 9, *GRAY)
            cmds += text_line(420, row_y, state, "F1", 9, *ACCENT)
    y -= len(stat_rows) * 15 + 10

    c, y = section_header(40, y, "Komandni komandy dlia demonstratsii")
    cmds += c
    c, y = code_block(44, y, [
        "# 1. Usі 99 testiv",
        "python run_tests.py",
        "",
        "# 2. Naskriznyi E2E-stsenarii (4 kroky avtomat.)",
        "python run_tests.py --e2e",
        "",
        "# 3. Optymizatsiia keshu (kholodnyi vs haryachyi start)",
        "rm -f data/gtfs_static/.network_cache.pkl",
        "python -c \"import time; from citymove.dataio import load_network;",
        "           t0=time.time(); load_network('data/gtfs_static',use_cache=True);",
        "           print(f'Kholodnyi: {time.time()-t0:.4f} s')\"",
        "python -c \"... use_cache=True ... print(f'Haryachyi: ...')\"",
        "",
        "# 4. Poshuk marshrutu na realnomu fidi",
        "python -m src.citymove.cli route --from 'st. Starovokzalna'",
        "   --to 'Mykh Borshchahivka' --time 06:00",
    ])
    cmds += c

    y -= 6
    c, y = section_header(40, y, "Plan na Sprint 2 — hlobalizatsiia merezhi")
    cmds += c
    sprint2 = [
        "Rol' A: mahichni metody __iter__/__len__/__contains__, klas Schedule, serializatsiia JSON",
        "Rol' B: henerat. iter_stop_times, menedzher kontekstu GtfsFeed dlia zip-arkhiviv",
        "Rol' C: NumPy-matrytsi, Floyd-Uorshell vs Deikstra, izokhrony 15/30/45 khv",
        "Rol' D: Pandas-konveier groupby/merge/pivot_table, heatmap zavantazhenosti",
        "Rol' E: GUI Tkinter z interaktyvnoiu kartoiu ta klik-marshrutyzatsieiu",
        "Spilne: pishkhidni perekhody mizh blyzy'kmy zupynkamy (GPS + config.json)",
    ]
    for item in sprint2:
        c, y = bullet(55, y, item, size=10)
        cmds += c

    cmds += rect_filled(0, 0, page_w, 30, *BLUE)
    cmds += text_line(40, 10, "CityMove | Sprint 1 | Laquta O.", "F1", 9, *LBLUE)
    cmds += text_line(480, 10, "5 / 5", "F1", 9, *LBLUE)
    return cmds


# ---------------------------------------------------------------------------
# Головна функція
# ---------------------------------------------------------------------------

def main():
    out_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "CityMove_Sprint1_Laquta.pdf"
    )

    pdf = PDFWriter()

    # Реєструємо шрифти
    f_regular = pdf._add_font("Helvetica")
    f_bold    = pdf._add_font("Helvetica-Bold")
    f_mono    = pdf._add_font("Courier")

    font_ids = {"F1": f_regular, "F2": f_bold, "F3": f_mono}

    pages = [
        page_cover(),
        page_week1(),
        page_week23(),
        page_week4(),
        page_summary(),
    ]

    data = pdf.build_pdf(pages, font_ids)

    with open(out_path, "wb") as f:
        f.write(data)

    print(f"PDF zberezheno: {out_path}")
    print(f"Rozmir:         {len(data) // 1024} KB")


if __name__ == "__main__":
    main()
