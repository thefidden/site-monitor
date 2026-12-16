import asyncio

from playwright.async_api import Playwright


class Const:
    BASE_DIR: str = ''
    USER_PROFILES_DIR: str = ''
    PLAYWRIGHT: Playwright | None = None
    URL_BLACKLIST: set[str] = {}
    TAB_LIMIT: asyncio.Semaphore | None = None
