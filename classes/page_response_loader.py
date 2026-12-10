import asyncio
import random
from itertools import cycle
from functools import wraps

from playwright.async_api import BrowserContext, Route

from classes.const import Const
from classes.page_response import PageResponse

__all__ = ['load_response']

_SLEEP_MIN_SEC = 3
_SLEEP_MAX_SEC = 5

_HOST_TAB_LIMIT: dict[str, asyncio.Semaphore] = {}
_HOST_FREQUENCY_LIMIT: dict[str, asyncio.Semaphore] = {}

_BROWSER_TAB_LIMIT = asyncio.Semaphore(5)

_HOST_PROXY_ITERATOR: dict = {}
_HOST_BROWSER_CONTEXT: dict[str, BrowserContext] = {}

_PROXIES = (
    None,
    {'server': 'http://127.0.0.1:50550'},
    {'server': 'http://127.0.0.1:50650'},
    {'server': 'http://127.0.0.1:50750'}
)
# _PROXIES = (
#     None,
# )

# 3 попытки для каждого прокси
_ATTEMPTS = len(_PROXIES) * 3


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


def _with_browser_context(func: callable):
    """Назначить хосту его контекст браузера"""

    async def block_unneeded_resources(route: Route) -> None:
        if route.request.resource_type in {'media', 'image', 'stylesheet', 'font'}:
            await route.abort()
        else:
            await route.continue_()

    @wraps(func)
    async def wrapper(url: str, host: str):
        async def new_context():
            if _HOST_BROWSER_CONTEXT.get(host, None) is not None:
                await _HOST_BROWSER_CONTEXT[host].close()

            proxy_iterator = _HOST_PROXY_ITERATOR.setdefault(host, cycle(_PROXIES))
            proxy = next(proxy_iterator)

            _HOST_BROWSER_CONTEXT[host] = await Const.BROWSER_CHROMIUM.new_context(
                service_workers='block',
                accept_downloads=False,
                proxy=proxy
            )
            await _HOST_BROWSER_CONTEXT[host].route('**/*', block_unneeded_resources)

        if _HOST_BROWSER_CONTEXT.get(host, None) is None:
            await new_context()

        if (result := await func(url, host)) is None:
            await new_context()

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
@_with_browser_context
@_with_host_tab_limit
@_with_host_frequency_limit
@_with_browser_tab_limit
async def load_response(url: str, host: str) -> PageResponse | None:
    tab = None

    try:
        tab = await _HOST_BROWSER_CONTEXT[host].new_page()
        await tab.route(
            "**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,mp4}",
            lambda route: route.abort(),
        )
        response = await tab.goto(url, wait_until="domcontentloaded", timeout=15000)

        try:
            await tab.wait_for_selector('a[href], div[href], data-download-url[href]', timeout=5000)
        except TimeoutError:
            pass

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
