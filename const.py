import asyncio

from pathlib import Path

BASE_DIR = Path.cwd().resolve()
USER_PROFILES_DIR = Path(BASE_DIR, 'user-profile').resolve()

URL_BLACKLIST_PATH = Path(BASE_DIR, 'url-blacklist-regexp.json').resolve()
CSS_SELECTOR_BLACKLIST_PATH = Path(BASE_DIR, 'css-selector-blacklist.json').resolve()

LOGGER_FILE_HANDLER_PATH = Path(BASE_DIR, 'service.log').resolve()

BROWSER_PROXIES = (
    {'server': 'http://127.0.0.1:50650'},  # Russia WARP
    {'server': 'http://127.0.0.1:51150'},  # Finland WARP
    {'server': 'http://127.0.0.1:50550'},  # Netherlands Proton
    {'server': 'http://127.0.0.1:51250'},  # Russia
    # None  # Напрямую
)

BROWSER_CONTEXT_NUMBER_LIMIT = asyncio.Semaphore(5)
"""Ограничение количества открытых контекстов браузера"""

BROWSER_TAB_NUMBER_LIMIT = asyncio.Semaphore(5)
"""Ограничение количества открытых вкладок между всеми контекстами браузера"""

GET_PAGE_ATTEMPTS = len(BROWSER_PROXIES)
"""Количество попыток получения успешного ответа по ссылке"""

GET_PAGE_SLEEP_MIN_SEC = 3
"""Минимальная длительность ожидания после запроса к хосту"""

GET_PAGE_SLEEP_MAX_SEC = 5
"""Максимальная длительность ожидания после запроса к хосту"""

DOWNLOAD_ALLOWED_EXTENSIONS = {'.pdf'}
"""Разрешенные расширения файлов для скачивания"""

class DownloadStarted:
    """Маркер начала скачивания."""


DOWNLOAD_STARTED = DownloadStarted()
"""Общий объект для обозначения начала скачивания файла"""

REDIRECT_EXTERNAL = object()
"""Общий объект для обозначения перенаправления на внешний источник"""
