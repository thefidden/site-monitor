import logging
import json
from const import CSS_SELECTOR_BLACKLIST_PATH

logger = logging.getLogger('logger.' + __name__)

__all__ = ['import_blacklist', 'get_host_blacklist']

_BLACKLIST: dict[str, list[str]] = {}


def import_blacklist() -> None:
    global _BLACKLIST

    try:
        logger.info(f'Импорт черного списка CSS-селекторов')

        with open(CSS_SELECTOR_BLACKLIST_PATH, encoding = 'utf-8') as file:
            _BLACKLIST = json.load(file)

    except FileNotFoundError:
        logger.error(f'Файл с черным список CSS-селекторов не найден')

    except json.JSONDecodeError:
        logger.error(f'Ошибка чтения файла с черным списком CSS-селекторов')

    except Exception as e:
        logger.error(f'Ошибка импорта черного списка CSS-селекторов: {e}')


def get_host_blacklist(host: str) -> list[str]:
    return _BLACKLIST.get('', []) + _BLACKLIST.get(host, [])
