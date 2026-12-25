import logging
from typing import Optional
import json
import re
from urllib.parse import urlsplit

from const import URL_BLACKLIST_PATH

logger = logging.getLogger('logger.' + __name__)

__all__ = ['import_blacklist', 'is_blacklisted']

_BLACKLIST_PATTERNS: dict[str, re.Pattern] = {}


def import_blacklist() -> None:
    global _BLACKLIST_PATTERNS

    try:
        logger.info(f'Импорт черного списка регулярных выражений ссылок')

        blacklists = json.loads(URL_BLACKLIST_PATH.read_text(encoding = 'utf-8-sig'))
        _BLACKLIST_PATTERNS = {
            host: re.compile('|'.join(f'(?:{pattern})' for pattern in patterns) if patterns else r'(?!)')
            for host, patterns in blacklists.items()
        }

    except Exception as e:
        logger.error(f'Ошибка импорта черного списка регулярных выражений ссылок: {e}')
        _BLACKLIST_PATTERNS = {}


def is_blacklisted(url: str, host: Optional[str] = None) -> bool:
    host = host if host is not None else (urlsplit(url).hostname or '')
    return any(
        pattern is not None and pattern.search(url) is not None
        for pattern in (_BLACKLIST_PATTERNS.get(''), _BLACKLIST_PATTERNS.get(host))
    )
