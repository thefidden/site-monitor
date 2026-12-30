import asyncio

from typing import Literal, Optional

from pathlib import Path
from playwright.async_api import Playwright

PLAYWRIGHT: Optional[Playwright] = None

BASE_DIR = Path.cwd().resolve()
USER_PROFILES_DIR = Path(BASE_DIR, 'user-profile').resolve()

URL_BLACKLIST_PATH = Path(BASE_DIR, 'url-blacklist-regexp.json').resolve()
CSS_SELECTOR_BLACKLIST_PATH = Path(BASE_DIR, 'css-selector-blacklist.json').resolve()

LOGGER_FILE_HANDLER_PATH = Path(BASE_DIR, 'logs/service.log').resolve()

BROWSER_CONTEXT_NUMBER_LIMIT = asyncio.Semaphore(5)
"""Ограничение количества открытых контекстов браузера"""

BROWSER_TAB_NUMBER_LIMIT = asyncio.Semaphore(5)
"""Ограничение количества открытых вкладок между всеми контекстами браузера"""

GET_LINK_ATTEMPTS: int
"""Количество попыток получения успешного ответа по ссылке"""

GET_LINK_SLEEP_SEC_MIN: int
"""Минимальная длительность ожидания после запроса к хосту"""

GET_LINK_SLEEP_SEC_MAX: int
"""Максимальная длительность ожидания после запроса к хосту"""

DOWNLOAD_ALLOWED_EXTENSIONS = {'.pdf'}
"""Разрешенные расширения файлов для скачивания"""

DOWNLOAD_STARTED = object()
"""Общий объект для обозначения начала скачивания файла"""

REDIRECT_EXTERNAL = object()
"""Общий объект для обозначения перенаправления на внешний источник"""

MODE: Literal['aggressive', 'passive']
"""Режим работы программы"""

BROWSER_PROXIES: list[dict[str, str] | None]
"""Прокси-серверы для браузера"""

WITH_URL_BLACKLIST: bool
"""Применять черные списки ссылок при сканировании сайтов"""

WITH_CSS_SELECTOR_BLACKLIST: bool
"""Применять черные списки CSS-селекторов при сканировании сайтов"""

MAX_LINKS_PER_WEBSITE: int
"""Максимальное количество сканированных внутренних ссылок для сайта"""

WITH_SAVED_DATA: bool
"""Игнорировать сохраненные данные вебсайтов"""
