"""Версіоноване кешування побудованої транспортної мережі (роль B)."""

import pickle
from pathlib import Path

from ..domain import Network

DEFAULT_CACHE_FILENAME = ".network_cache.pkl"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parents[3] / "data" / "cache"
CACHE_VERSION = 2


def is_cache_valid(folder: str | Path, cache_file: str | Path) -> bool:
    """
    Перевіряє, чи файл кешу існує та чи він свіжіший за всі вихідні GTFS-файли (*.txt).

    :param folder: шлях до папки з файлами GTFS
    :param cache_file: шлях до файлу кешу
    :return: True, якщо кеш існує і жоден .txt файл не змінювався після нього
    """
    cache_path = Path(cache_file)
    folder_path = Path(folder)
    if not cache_path.exists():
        return False

    try:
        cache_mtime = cache_path.stat().st_mtime
        for txt_file in folder_path.glob("*.txt"):
            if txt_file.stat().st_mtime > cache_mtime:
                return False
        return True
    except OSError:
        return False


def save_network_cache(network: Network, cache_file: str | Path) -> None:
    """
    Зберігає об'єкт Network із версією формату у бінарний кеш за допомогою pickle.

    :param network: побудована мережа
    :param cache_file: цільовий шлях до файлу кешу
    """
    cache_path = Path(cache_file)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": CACHE_VERSION, "network": network}
    with open(cache_path, "wb") as f:
        pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)


def load_network_cache(cache_file: str | Path) -> Network:
    """
    Завантажує об'єкт Network із версіонованого бінарного файлу кешу.

    :param cache_file: шлях до файлу кешу
    :return: відновлений об'єкт Network
    :raises OSError, pickle.PickleError, ValueError: якщо файл пошкоджено або версія кешу застаріла
    """
    cache_path = Path(cache_file)
    with open(cache_path, "rb") as f:
        payload = pickle.load(f)
    if not isinstance(payload, dict) or payload.get("version") != CACHE_VERSION:
        raise ValueError(f"Застаріла або невалідна версія кешу (очікується v{CACHE_VERSION})")
    network = payload.get("network")
    if not isinstance(network, Network):
        raise ValueError("Кеш не містить валідного об'єкта Network")
    return network
