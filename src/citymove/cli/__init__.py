"""Публічний API пакета cli."""
from .commands import (
    _route_patterns,
    EXPECTED_ERRORS,
    parse_time,
    format_time,
    resolve_stop,
    handle_route,
    handle_stats,
    handle_draw,
    handle_export,
    handle_gui,
    print_route_info,
    print_feed_stats,
    Command,
    RouteCommand,
    StatsCommand,
    DrawCommand,
    ExportCommand,
    GuiCommand,
    COMMANDS,
    HANDLERS,
)
from .main import (
    create_parser,
    main,
)


def __getattr__(name: str) -> object:
    """Зберігає попередні константи без читання конфігурації під час імпорту."""
    if name not in {"CONFIG", "DEFAULT_FEED", "DEFAULT_PENALTY", "SETTINGS"}:
        raise AttributeError(name)
    from ..infra import Settings

    settings = Settings.load()
    return {
        "CONFIG": settings.as_dict(),
        "DEFAULT_FEED": settings.default_feed_path,
        "DEFAULT_PENALTY": float(settings.transfer_penalty_min),
        "SETTINGS": settings,
    }[name]
