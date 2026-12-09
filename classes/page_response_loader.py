import asyncio
import random
from functools import wraps

from classes.const import Const
from classes.page_response import PageResponse

__all__ = ['load_response']

_SLEEP_MIN_SEC = 3
_SLEEP_MAX_SEC = 5
_ATTEMPTS = 5
_BROWSER_TAB_LIMIT = asyncio.Semaphore(5)
_HOST_TAB_LIMIT: dict[str, asyncio.Semaphore] = {}
_HOST_FREQUENCY_LIMIT: dict[str, asyncio.Semaphore] = {}


def _with_browser_tab_limit(func: callable):
    """Ограничить общее количество одновременно открытых вкладок браузера"""

    @wraps(func)
    async def wrapper(*args, **kwargs):
        async with _BROWSER_TAB_LIMIT:
            return await func(*args, **kwargs)

    return wrapper


def _with_host_tab_limit(func):
    """Ограничить количество одновременно открытых вкладок браузера для хоста"""

    @wraps(func)
    async def wrapper(url: str, host: str):
        host_key = host.rstrip(".").encode("idna").decode("ascii").lower()

        async with _HOST_TAB_LIMIT.setdefault(host_key, asyncio.Semaphore(1)):
            return await func(url, host)

    return wrapper


def _with_host_frequency_limit(func):
    """Ограничить частоту запросов к хосту за счет `asyncio.sleep()`"""

    @wraps(func)
    async def wrapper(url: str, host: str):
        host_key = host.rstrip(".").encode("idna").decode("ascii").lower()

        async with _HOST_FREQUENCY_LIMIT.setdefault(host_key, asyncio.Semaphore(1)):
            result = await func(url, host)
            await asyncio.sleep(random.uniform(_SLEEP_MIN_SEC, _SLEEP_MAX_SEC))
            return result

    return wrapper


def _with_attempts(func: callable):
    """Ограничить количество попыток"""

    @wraps(func)
    async def wrapper(*args, **kwargs):
        for _ in range(_ATTEMPTS):
            if result := await func(*args, **kwargs):
                return result
        else:
            return None

    return wrapper


def _with_host_delay(func: callable):
    """Добавить ожидание после запроса к странице"""

    @wraps(func)
    async def wrapper(*args, **kwargs):
        result = await func(*args, **kwargs)
        await asyncio.sleep(random.uniform(_SLEEP_MIN_SEC, _SLEEP_MAX_SEC))
        return result

    return wrapper


@_with_attempts
@_with_host_tab_limit
@_with_host_frequency_limit
@_with_browser_tab_limit
async def load_response(url: str, host: str) -> PageResponse | None:
    tab = None

    try:
        tab = await Const.BROWSER_CONTEXT.new_page()
        await tab.route(
            "**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,mp4}",
            lambda route: route.abort(),
        )
        response = await tab.goto(url, wait_until="domcontentloaded", timeout=15000)

        if response is None or response.status in {404, 500}:
            return None

        return PageResponse(
            status_code=response.status,
            base_url=await tab.evaluate('document.baseURI'),
            url=response.url,
            html=await tab.content()
        )

    except:
        return None

    finally:
        if tab is not None:
            await tab.close()
