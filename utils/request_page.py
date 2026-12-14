import asyncio
import random
from functools import wraps
from itertools import cycle
from pathlib import Path

from fake_useragent import UserAgent
from playwright.async_api import BrowserContext, Route, Error as PlaywrightError, \
    TimeoutError as PlaywrightTimeoutError
from playwright.async_api._generated import Page

from classes.const import Const
from classes.page_response import GetResponse, HeadResponse

__all__ = ['get']

_SLEEP_MIN_SEC = 0
_SLEEP_MAX_SEC = 0

_HOST_TAB_LIMIT: dict[str, asyncio.Semaphore] = {}
_HOST_FREQUENCY_LIMIT: dict[str, asyncio.Semaphore] = {}

_CONTEXTS_LIMIT = asyncio.Semaphore(5)
_BROWSER_TABS_LIMIT = asyncio.Semaphore(5)

_HOST_PROXY_INDEXES: dict[str, int] = {}
_HOST_BROWSER_CONTEXTS: dict[str, BrowserContext] = {}
_HOST_LOCKS: dict[str, asyncio.Lock] = {}
_DOWNLOAD = object()

_PROXIES = (
    None,  # Напрямую
    {'server': 'http://127.0.0.1:50650'},  # Russia WARP
    {'server': 'http://127.0.0.1:50750'},  # Tor -> WARP
    {'server': 'http://127.0.0.1:50550'},  # Netherlands Proton
)

# 3 попытки для каждого прокси
_ATTEMPTS = len(_PROXIES) * 3


def _with_browser_tab_limit(func: callable):
    """Ограничить общее количество одновременно открытых вкладок браузера"""

    @wraps(func)
    async def wrapper(url: str, host: str):
        async with _BROWSER_TABS_LIMIT:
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
        async def new_context(new_proxy: bool = True):
            if _HOST_BROWSER_CONTEXTS.get(host, None) is not None:
                await _HOST_BROWSER_CONTEXTS[host].close()

            proxy = _PROXIES[(_HOST_PROXY_INDEXES.setdefault(host, 0) + new_proxy) % len(_PROXIES)]
            user_agent = UserAgent(browsers = ['Chrome'], platforms = ['desktop']).random

            user_data_dir = Path(Const.USER_PROFILES_DIR, host)
            user_data_dir.mkdir(exist_ok = True, parents = True)

            _HOST_BROWSER_CONTEXTS[host] = await Const.PLAYWRIGHT.chromium.launch_persistent_context(
                user_data_dir,
                service_workers = 'block',
                accept_downloads = False,
                proxy = proxy,
                user_agent = user_agent,
                headless = True,
                chromium_sandbox = True,
                args = [
                    '--blink-settings=imagesEnabled=false',
                    '--autoplay-policy=document-user-activation-required',
                    '--disable-gpu',
                    '--disable-software-rasterizer',
                    '--disable-dev-shm-usage',
                    '--disable-extensions',
                    '--disable-component-extensions-with-background-pages',
                    '--disable-background-networking',
                    '--disable-sync',
                    '--disable-translate',
                    '--mute-audio',
                    '--disable-default-apps',
                    '--no-first-run',
                    '--disable-background-timer-throttling',
                    '--disable-backgrounding-occluded-windows',
                    '--disable-renderer-backgrounding',
                    '--wm-window-animations-disabled'
                ]
            )

            if new_proxy:
                print(f'Смена прокси для {host}: {proxy}')

        host_key = host.rstrip(".").encode("idna").decode("ascii").lower()
        lock = _HOST_LOCKS.setdefault(host_key, asyncio.Lock())

        async with lock:
            async with _CONTEXTS_LIMIT:
                try:
                    if _HOST_BROWSER_CONTEXTS.get(host, None) is None:
                        await new_context(new_proxy = False)

                    if (result := await func(url, host)) is None:
                        await new_context(new_proxy = True)

                    print(f'URL: {url} | Получен успешный ответ от {_PROXIES[_HOST_PROXY_INDEXES[host]]}')

                    return result

                finally:
                    if (context := _HOST_BROWSER_CONTEXTS.pop(host, None)) is not None:
                        await context.close()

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
async def get(url: str, host: str) -> GetResponse | None:
    tab: Page | None = None

    try:
        tab = await _HOST_BROWSER_CONTEXTS[host].new_page()
        response = await tab.goto(url, wait_until = "domcontentloaded", timeout = 15000)

        if response is None or response.status in {403, 404, 500}:
            print(f'URL {url} | HTTP-статус: {response.status if response is not None else "нет ответа"}')
            return None

        try:
            await tab.wait_for_selector('a[href], div[href], div[data-download-url]', state = 'attached',
                                        timeout = 15000)
        except PlaywrightTimeoutError:
            pass

        return GetResponse(
            status_code = response.status,
            base_url = await tab.evaluate('document.baseURI'),
            initial_url = url,
            final_url = response.url,
            html = await tab.content()
        )

    except PlaywrightError as e:
        if 'Download is starting' in str(e):
            print(f'URL {url} | Пропущен: начинается скачивание файла')
            return _DOWNLOAD

        print(f'URL {url} | Ошибка Playwright: {e}')
        return None

    except Exception as e:
        print(f'URL {url} | Ошибка загрузки GET-запроса: {e}')
        return None

    finally:
        if tab is not None:
            await tab.close()


@_with_attempts
@_with_browser_context
@_with_host_tab_limit
@_with_host_frequency_limit
@_with_browser_tab_limit
async def head(url: str, host: str) -> HeadResponse | None:
    def handle_route(route: Route) -> None:
        if route.request.is_navigation_request():
            route.continue_(method = 'HEAD')
        else:
            route.abort()

    tab: Page | None = None

    try:
        tab = await _HOST_BROWSER_CONTEXTS[host].new_page()
        await tab.route(
            "**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,mp4}",
            lambda route: route.abort(),
        )
        await tab.route('**/*', handle_route)
        response = await tab.goto(url, wait_until = "domcontentloaded", timeout = 15000)

        if response is None or response.status in {403, 404, 500}:
            print(f'URL {url} | HTTP-статус: {response.status if response is not None else "нет ответа"}')
            return None

        return HeadResponse(
            status_code = response.status,
            base_url = await tab.evaluate('document.baseURI'),
            initial_url = url,
            final_url = response.url,
        )

    except Exception as e:
        print(f'URL {url} | Ошибка загрузки HEAD-запроса')

    finally:
        if tab is not None:
            await tab.close()
