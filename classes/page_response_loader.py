import asyncio
import random
from itertools import cycle
from functools import wraps

from playwright.async_api import BrowserContext, Route, Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError

from classes.const import Const
from classes.page_response import PageResponse

__all__ = ['load_response']

_SLEEP_MIN_SEC = 2
_SLEEP_MAX_SEC = 3

_HOST_TAB_LIMIT: dict[str, asyncio.Semaphore] = {}
_HOST_FREQUENCY_LIMIT: dict[str, asyncio.Semaphore] = {}

_BROWSER_TAB_LIMIT = asyncio.Semaphore(5)

_HOST_PROXY_ITERATOR: dict = {}
_HOST_BROWSER_CONTEXT: dict[str, BrowserContext] = {}
_DOWNLOAD = object()

_PROXIES = (
    None,  # Напрямую
    {'server': 'http://127.0.0.1:50650'},  # Russia WARP
    {'server': 'http://127.0.0.1:50750'},  # Tor -> WARP
    {'server': 'http://127.0.0.1:50550'},  # Netherlands Proton
)
# _PROXIES = (
#     None,
# )

# 3 попытки для каждого прокси
_ATTEMPTS = len(_PROXIES) * 3


def _with_browser_tab_limit(func: callable):
    """Ограничить общее количество одновременно открытых вкладок браузера"""

    @wraps(func)
    async def wrapper(url: str, host: str):
        async with _BROWSER_TAB_LIMIT:
            return await func(url, host)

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

    @wraps(func)
    async def wrapper(url: str, host: str):
        async def block_unneeded_resources(route: Route) -> None:
            if route.request.resource_type in {'media', 'image', 'stylesheet', 'font'}:
                await route.abort()
            else:
                await route.continue_()

        async def new_context():
            if _HOST_BROWSER_CONTEXT.get(host, None) is not None:
                await _HOST_BROWSER_CONTEXT[host].close()

            proxy_iterator = _HOST_PROXY_ITERATOR.setdefault(host, cycle(_PROXIES))
            proxy = next(proxy_iterator)

            major = Const.BROWSER_CHROMIUM.version.split('.')[0]
            _HOST_BROWSER_CONTEXT[host] = await Const.BROWSER_CHROMIUM.new_context(
                service_workers='block',
                accept_downloads=False,
                proxy=proxy,
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                           'AppleWebKit/537.36 (KHTML, like Gecko) '
                           f'Chrome/{major}.0.0.0 Safari/537.36'
            )
            await _HOST_BROWSER_CONTEXT[host].route('**/*', block_unneeded_resources)

            print(f'Смена прокси для {host}: {proxy}')

        if _HOST_BROWSER_CONTEXT.get(host, None) is None:
            await new_context()

        if (result := await func(url, host)) is None:
            await new_context()

        return result

    return wrapper


def _with_attempts(func: callable):
    """Ограничить количество попыток"""

    @wraps(func)
    async def wrapper(url: str, host: str):
        for attempt in range(_ATTEMPTS):
            print(f'URL {url} | Попытка {attempt + 1}')

            result = await func(url, host)
            if result is _DOWNLOAD:
                return None
            if result:
                return result
        else:
            print(f'URL {url} | Не удалось получить ответ за {_ATTEMPTS} попыток')
            return None

    return wrapper


def _with_host_delay(func: callable):
    """Добавить ожидание после запроса к странице"""

    @wraps(func)
    async def wrapper(url: str, host: str):
        result = await func(url, host)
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

        if response is None or response.status in {404, 500}:
            print(f'URL {url} | HTTP-статус: {response.status if response is not None else "нет ответа"}')
            return None

        try:
            await tab.wait_for_selector('a[href], div[href], div[data-download-url]', state='attached', timeout=15000)
        except PlaywrightTimeoutError:
            pass

        return PageResponse(
            status_code=response.status,
            base_url=await tab.evaluate('document.baseURI'),
            url=response.url,
            html=await tab.content()
        )

    except PlaywrightError as e:
        if 'Download is starting' in str(e):
            print(f'URL {url} | Пропущен: начинается скачивание файла')
            return _DOWNLOAD

        print(f'URL {url} | Ошибка Playwright: {e}')
        return None

    except Exception as e:
        print(f'URL {url} | Ошибка загрузки: {e}')
        return None

    finally:
        if tab is not None:
            await tab.close()
