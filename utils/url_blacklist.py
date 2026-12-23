import re
from const import URL_BLACKLIST_PATH

__all__ = ['import_blacklist', 'is_blacklisted']


_BLACKLIST_PATTERN: re.Pattern


def import_blacklist() -> None:
    global _BLACKLIST_PATTERN

    fragments: list[str] = [
        line
        for line in URL_BLACKLIST_PATH.read_text(encoding = 'utf-8').splitlines()
        if line.strip()
    ]
    patterns = [
        '.*'.join(re.escape(part) for part in fragment.split('*'))
        for fragment in fragments
    ]
    _BLACKLIST_PATTERN = re.compile('|'.join(patterns)) if patterns else None


def is_blacklisted(url: str) -> bool:
    return _BLACKLIST_PATTERN is not None and _BLACKLIST_PATTERN.search(url) is not None
