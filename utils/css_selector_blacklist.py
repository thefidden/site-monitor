import json
from const import CSS_SELECTOR_BLACKLIST_PATH

__all__ = ['import_blacklist', 'get_host_blacklist']


_BLACKLIST: dict[str, list[str]] = {}


def import_blacklist() -> None:
    global _BLACKLIST

    try:
        with open(CSS_SELECTOR_BLACKLIST_PATH, encoding = 'utf-8') as file:
            _BLACKLIST = json.load(file)
    except FileNotFoundError:
        print(f'Файл с черным список CSS-селекторов не найден')
    except json.JSONDecodeError:
        print(f'Ошибка чтения файла с черным списком CSS-селекторов')


def get_host_blacklist(host: str) -> list[str]:
    return _BLACKLIST.get(host, [])
