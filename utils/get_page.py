import asyncio
import random
from functools import wraps
from pathlib import Path
from pathlib import PurePosixPath

from fake_useragent import UserAgent
from playwright.async_api import BrowserContext, Route, Error as PlaywrightError, \
    TimeoutError as PlaywrightTimeoutError, Download
from playwright.async_api._generated import Page

from classes.const import Const
from classes.download_response import DownloadResponse
from classes.page_response import PageResponse

__all__ = ['get']

from utils.utils import process_document_download

_SLEEP_MIN_SEC = 3
_SLEEP_MAX_SEC = 5

_HOST_TAB_LIMIT: dict[str, asyncio.Semaphore] = {}
_HOST_FREQUENCY_LIMIT: dict[str, asyncio.Semaphore] = {}

_CONTEXTS_LIMIT = asyncio.Semaphore(5)
_BROWSER_TABS_LIMIT = asyncio.Semaphore(5)

_HOST_PROXY_INDEXES: dict[str, int] = {}
_HOST_BROWSER_CONTEXTS: dict[str, BrowserContext] = {}
_HOST_LOCKS: dict[str, asyncio.Lock] = {}
_DOWNLOAD = object()

_PROXIES = (
    {'server': 'http://127.0.0.1:50650'},  # Russia WARP
    {'server': 'http://127.0.0.1:51150'},  # Finland WARP
    {'server': 'http://127.0.0.1:50550'},  # Netherlands Proton
    {'server': 'http://127.0.0.1:51250'},  # Russia
    # None  # Напрямую
)

_ATTEMPTS = len(_PROXIES)
_SUPPORTED_DOWNLOAD_EXTENSIONS = {'.pdf'}


def _with_url_blacklist(func: callable):
    """Проверить, что ссылка не находится в черном списке ссылок"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> PageResponse | DownloadResponse | None:
        if url not in Const.URL_BLACKLIST:
            return await func(url, host)
        else:
            print(f'Пропуск ссылки {url}: ссылка находится в черном списке ссылок')
            return None

    return wrapper


def _with_browser_tab_limit(func: callable):
    """Ограничить общее количество одновременно открытых вкладок браузера"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> PageResponse | DownloadResponse | None:
        async with _BROWSER_TABS_LIMIT:
            return await func(url, host)

    return wrapper


def _with_host_tab_limit(func):
    """Ограничить количество одновременно открытых вкладок браузера для хоста"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> PageResponse | DownloadResponse | None:
        host_key = host.rstrip(".").encode("idna").decode("ascii").lower()

        async with _HOST_TAB_LIMIT.setdefault(host_key, asyncio.Semaphore(1)):
            return await func(url, host)

    return wrapper


def _with_host_frequency_limit(func):
    """Ограничить частоту запросов к хосту за счет `asyncio.sleep()`"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> PageResponse | DownloadResponse | None:
        host_key = host.rstrip(".").encode("idna").decode("ascii").lower()

        async with _HOST_FREQUENCY_LIMIT.setdefault(host_key, asyncio.Semaphore(1)):
            if (result := await func(url, host)) is not None:
                await asyncio.sleep(random.uniform(_SLEEP_MIN_SEC, _SLEEP_MAX_SEC))
            return result

    return wrapper


def _with_browser_context(func: callable):
    """Назначить хосту его контекст браузера"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> PageResponse | DownloadResponse | None:
        async def new_context(new_proxy: bool = True):
            if _HOST_BROWSER_CONTEXTS.get(host, None) is not None:
                await _HOST_BROWSER_CONTEXTS[host].close()

            proxy_index = _HOST_PROXY_INDEXES[host] = (_HOST_PROXY_INDEXES.get(host, 0) + new_proxy) % len(_PROXIES)
            proxy = _PROXIES[proxy_index]
            user_agent = UserAgent(browsers = ['Chrome'], platforms = ['desktop']).random

            user_data_dir = Path(Const.USER_PROFILES_DIR, host)
            user_data_dir.mkdir(exist_ok = True, parents = True)

            _HOST_BROWSER_CONTEXTS[host] = await Const.PLAYWRIGHT.chromium.launch_persistent_context(
                user_data_dir,
                service_workers = 'block',
                proxy = proxy,
                user_agent = user_agent,
                headless = True,
                chromium_sandbox = True,
                accept_downloads = True,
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

                    elif result is not _DOWNLOAD and result.ok:
                        print(f'URL: {url} | Получен успешный ответ от прокси {_PROXIES[_HOST_PROXY_INDEXES[host]]}')

                    return result

                finally:
                    if (context := _HOST_BROWSER_CONTEXTS.pop(host, None)) is not None:
                        await context.close()

    return wrapper


def _with_attempts(func: callable):
    """Ограничить количество попыток"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> PageResponse | DownloadResponse | None:
        attempts, attempt = _ATTEMPTS, -1
        result: PageResponse | DownloadResponse | _DOWNLOAD | None = None
        last_response: PageResponse | None = None

        while (attempt := attempt + 1) < attempts:
            print(f'URL {url} | Попытка {attempt + 1}')

            result = await func(url, host)

            if result is _DOWNLOAD:
                return None
            if isinstance(result, PageResponse):
                last_response = result
                if result.status_code == 404:
                    attempts = min(len(_PROXIES), attempt + len(_PROXIES))
            if result is not None and result.ok:
                return result
        else:
            print(f'URL {url} | Не удалось получить успешный ответ за {attempts} попыток')
            return last_response

    return wrapper


def _with_host_delay(func: callable):
    """Добавить ожидание после запроса к странице"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> PageResponse | DownloadResponse | None:
        result = await func(url, host)
        await asyncio.sleep(random.uniform(_SLEEP_MIN_SEC, _SLEEP_MAX_SEC))
        return result

    return wrapper


def _with_browser_tab(func: callable):
    """Создать вкладку браузера для страницы и обрабатывать ее состояние"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> PageResponse | DownloadResponse | _DOWNLOAD | None:
        tab = await _HOST_BROWSER_CONTEXTS[host].new_page()
        download_future = asyncio.get_running_loop().create_future()

        def on_download(download: Download) -> None:
            if not download_future.done():
                download_future.set_result(download)

        tab.on('download', on_download)

        try:
            return await func(tab, url, host)

        except PlaywrightTimeoutError:
            pass

        except PlaywrightError as e:
            if 'Download is starting' not in str(e):
                raise

            download: Download = await asyncio.wait_for(download_future, timeout = 15)
            suggested_filename = download.suggested_filename.replace('\\', '/').rsplit('/', 1)[-1]
            extension = PurePosixPath(suggested_filename).suffix.lower()

            if extension and extension not in _SUPPORTED_DOWNLOAD_EXTENSIONS:
                await download.cancel()
                print(f'URL {url} | Неподдерживаемый формат: {extension}')
                return _DOWNLOAD

            return DownloadResponse(
                initial_url = url,
                final_url = download.url,
                text = await process_document_download(download)
            )

        except Exception as e:
            print(f'URL {url} | Ошибка получения GET-запроса: {e}')
            return None

        finally:
            tab.remove_listener("download", on_download)

            if not download_future.done():
                download_future.cancel()

            await tab.close()

    return wrapper


@_with_url_blacklist
@_with_attempts
@_with_browser_context
@_with_host_tab_limit
@_with_host_frequency_limit
@_with_browser_tab_limit
@_with_browser_tab
async def get(tab: Page, url: str, host: str) -> PageResponse | None:
    async def abort_route(route: Route) -> None:
        await route.abort()

    await tab.route("**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,mp4,exe}", abort_route)
    response = await tab.goto(url, wait_until = "domcontentloaded", timeout = 10000)

    if response is None:
        print(f'URL {url} | Нет ответа')
        return None

    print(f'URL {url} | HTTP-статус: {response.status}')

    if response.ok:
        try:
            await tab.wait_for_selector(
                'a[href], div[href], div[data-download-url]',
                state = 'attached',
                timeout = 10000,
            )
        except PlaywrightTimeoutError:
            pass

    return PageResponse(
        status_code = response.status,
        ok = response.ok,
        base_url = await tab.evaluate('document.baseURI'),
        initial_url = url,
        final_url = response.url,
        html = await tab.content()
    )
