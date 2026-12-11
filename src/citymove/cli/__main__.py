"""Запуск пакета cli через python -m."""
from .main import main


if __name__ == "__main__":
    raise SystemExit(main(configure_logging=True))
