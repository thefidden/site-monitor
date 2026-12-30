import asyncio
import logging
import random
import playwright
from functools import wraps
from pathlib import Path, PurePosixPath
from typing import Union
from fake_useragent import UserAgent
from playwright.async_api._generated import Page
from playwright.async_api import BrowserContext, Route, Error as PlaywrightError, \
    TimeoutError as PlaywrightTimeoutError, Download

import const
from classes.response.download_response import DownloadResponse
from classes.response.invalid_response import InvalidResponse
from classes.response.page_response import PageResponse
from utils.url_blacklist import is_blacklisted
from utils.utils import process_document_download, host_owns_url

logger = logging.getLogger('logger.' + __name__)

__all__ = ['get']

_PLAYWRIGHT_LOCK = asyncio.Lock()

_HOST_TO_BROWSER_TAB_NUMBER_LIMIT: dict[str, asyncio.Semaphore] = {}
_HOST_TO_FREQUENCY_LIMIT: dict[str, asyncio.Semaphore] = {}

_HOST_TO_PROXY_INDEX: dict[str, int] = {}
_HOST_TO_BROWSER_CONTEXT: dict[str, BrowserContext] = {}
_HOST_TO_LOCK: dict[str, asyncio.Lock] = {}

_needs_new_context = lambda response: \
    isinstance(response, InvalidResponse) and response.reason in {'timeout', 'error'} or \
    isinstance(response, PageResponse) and not response.ok


def _with_url_filter(func: callable):
    """Фильтровать ссылки при помощи черного списка"""

    @wraps(func)
    async def wrapper(url: str, host: str) \
            -> Union[PageResponse, DownloadResponse, InvalidResponse]:

        if const.WITH_URL_BLACKLIST and is_blacklisted(url, host):
            logger.info(f'URL {url} | Пропуск ссылки из черного списка')
            return InvalidResponse(reason = 'blacklisted')

        elif not host_owns_url(url, host):
            logger.info(f'URL {url} | Пропуск внешней ссылки')
            return InvalidResponse(reason = 'external')

        else:
            return await func(url, host)

    return wrapper


def _with_attempts(func: callable):
    """Ограничить количество попыток"""

    @wraps(func)
    async def wrapper(url: str, host: str) \
            -> Union[PageResponse, DownloadResponse, InvalidResponse]:

        attempts, attempt = const.GET_LINK_ATTEMPTS, -1

        while (attempt := attempt + 1) < attempts:
            logger.info(f'URL {url} | Попытка {attempt + 1}')

            response: \
                Union[PageResponse, DownloadResponse, InvalidResponse] \
                = await func(url, host)

            if isinstance(response, InvalidResponse) and response.reason == 'external':
                return response

            if isinstance(response, DownloadResponse) or \
                    isinstance(response, PageResponse) and response.ok:
                return response

            elif isinstance(response, PageResponse) and not response.ok:
                attempts = min(len(const.BROWSER_PROXIES), attempt + len(const.BROWSER_PROXIES))

        else:
            logger.warning(f'URL {url} | Не удалось получить успешный ответ за {attempts} попыток')
            return response

    return wrapper


def _with_playwright(func: callable):
    """Запустить и использовать экземпляр `Playwright`"""

    @wraps(func)
    async def wrapper(url: str, host: str) \
            -> Union[PageResponse, DownloadResponse, InvalidResponse]:
        async with _PLAYWRIGHT_LOCK:
            if const.PLAYWRIGHT is None:
                const.PLAYWRIGHT = await playwright.async_api.async_playwright().start()

        return await func(url, host)

    return wrapper


def _with_browser_context(func: callable):
    """Назначить хосту его контекст браузера"""

    @wraps(func)
    async def wrapper(url: str, host: str) \
            -> Union[PageResponse, DownloadResponse, InvalidResponse]:

        async def new_context():
            proxy_index = _HOST_TO_PROXY_INDEX.setdefault(host, 0)
            proxy = const.BROWSER_PROXIES[proxy_index]
            user_agent = UserAgent(browsers = ['Chrome'], platforms = ['desktop']).random

            user_data_dir = Path(const.USER_PROFILES_DIR, host)
            user_data_dir.mkdir(exist_ok = True, parents = True)

            _HOST_TO_BROWSER_CONTEXT[host] = await const.PLAYWRIGHT.chromium.launch_persistent_context(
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

        host_key = host.rstrip(".").encode("idna").decode("ascii").lower()
        lock = _HOST_TO_LOCK.setdefault(host_key, asyncio.Lock())

        async with lock:
            async with const.BROWSER_CONTEXT_NUMBER_LIMIT:
                try:
                    if _HOST_TO_BROWSER_CONTEXT.get(host, None) is None:
                        await new_context()

                    response: \
                        Union[PageResponse, DownloadResponse, InvalidResponse] \
                        = await func(url, host)

                except PlaywrightTimeoutError as e:
                    logger.error(f'URL {url} | Таймаут Playwright: {e}')
                    response = InvalidResponse(reason = 'timeout', detail = str(e))

                except PlaywrightError as e:
                    logger.error(f'URL {url} | Ошибка Playwright: {e}')
                    response = InvalidResponse(reason = 'error', detail = str(e))

                finally:
                    if (context := _HOST_TO_BROWSER_CONTEXT.pop(host, None)) is not None:
                        try:
                            await context.close()
                        except PlaywrightError as e:
                            logger.warning(f'URL {url} | Не удалось закрыть контекст: {e}')

                if _needs_new_context(response):
                    _HOST_TO_PROXY_INDEX[host] = (_HOST_TO_PROXY_INDEX.get(host, 0) + 1) % len(const.BROWSER_PROXIES)

                return response

    return wrapper


def _with_host_tab_limit(func):
    """Ограничить количество одновременно открытых вкладок браузера для хоста"""

    @wraps(func)
    async def wrapper(url: str, host: str) \
            -> Union[PageResponse, DownloadResponse, InvalidResponse]:
        host_key = host.rstrip(".").encode("idna").decode("ascii").lower()

        async with _HOST_TO_BROWSER_TAB_NUMBER_LIMIT.setdefault(host_key, asyncio.Semaphore(1)):
            return await func(url, host)

    return wrapper


def _with_host_frequency_limit(func):
    """Ограничить частоту запросов к хосту за счет `asyncio.sleep()`"""

    @wraps(func)
    async def wrapper(url: str, host: str) \
            -> Union[PageResponse, DownloadResponse, InvalidResponse]:
        host_key = host.rstrip(".").encode("idna").decode("ascii").lower()

        async with _HOST_TO_FREQUENCY_LIMIT.setdefault(host_key, asyncio.Semaphore(1)):
            response: \
                Union[PageResponse, DownloadResponse, InvalidResponse] \
                = await func(url, host)

            if not _needs_new_context(response):
                await asyncio.sleep(random.uniform(
                    const.GET_LINK_SLEEP_SEC_MIN,
                    const.GET_LINK_SLEEP_SEC_MAX
                ))

            return response

    return wrapper


def _with_browser_tab_limit(func: callable):
    """Ограничить общее количество одновременно открытых вкладок браузера"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> \
            Union[PageResponse, DownloadResponse, InvalidResponse]:
        async with const.BROWSER_TAB_NUMBER_LIMIT:
            return await func(url, host)

    return wrapper


def _with_browser_tab(func: callable):
    """Создать вкладку браузера для страницы и обрабатывать ее состояние"""

    @wraps(func)
    async def wrapper(url: str, host: str) -> \
            Union[PageResponse, DownloadResponse, InvalidResponse]:

        def on_download(download: Download) -> None:
            if not download_future.done():
                download_future.set_result(download)

        tab = await _HOST_TO_BROWSER_CONTEXT[host].new_page()
        download_future = asyncio.get_running_loop().create_future()
        tab.on('download', on_download)

        try:
            response: \
                Union[PageResponse, DownloadResponse, object, InvalidResponse] \
                = await func(tab, url, host)

            if response is not const.DOWNLOAD_STARTED:
                return response

            try:
                download: Download = await asyncio.wait_for(download_future, timeout = 15)

            except asyncio.TimeoutError:
                return InvalidResponse(reason = 'timeout')

            if not host_owns_url(download.url, host):
                await download.cancel()
                return InvalidResponse(reason = 'external', final_url = download.url)

            suggested_filename = download.suggested_filename.replace('\\', '/').rsplit('/', 1)[-1]
            extension = PurePosixPath(suggested_filename).suffix.lower()

            if extension not in const.DOWNLOAD_ALLOWED_EXTENSIONS:
                await download.cancel()
                logger.info(f'URL {url} | Неподдерживаемый формат: {extension}')

            return DownloadResponse(
                initial_url = url,
                final_url = download.url,
                text = '' if extension not in const.DOWNLOAD_ALLOWED_EXTENSIONS else \
                    await process_document_download(download),
            )

        finally:
            tab.remove_listener("download", on_download)

            if not download_future.done():
                download_future.cancel()

            await tab.close()

    return wrapper


def _with_exception_handler(func: callable):
    @wraps(func)
    async def wrapper(tab: Page, url: str, host: str) \
            -> Union[PageResponse, DownloadResponse, object, InvalidResponse]:
        try:
            return await func(tab, url, host)

        except PlaywrightTimeoutError:
            logger.error(f'URL {url} | Таймаут')
            return InvalidResponse(reason = 'timeout')

        except PlaywrightError as e:
            if 'Download is starting' in str(e):
                logger.info(f'URL {url} | Начало загрузки файла')
                return const.DOWNLOAD_STARTED
            logger.error(f'URL {url} | {e}')
            return InvalidResponse(reason = 'error', detail = str(e))

        except Exception as e:
            logger.error(f'URL {url} | {e}')
            return InvalidResponse(reason = 'error', detail = str(e))

    return wrapper


@_with_url_filter
@_with_attempts
@_with_playwright
@_with_browser_context
@_with_host_tab_limit
@_with_host_frequency_limit
@_with_browser_tab_limit
@_with_browser_tab
@_with_exception_handler
async def get(tab: Page, url: str, host: str) -> Union[PageResponse, InvalidResponse]:
    async def abort_route(route: Route) -> None:
        await route.abort()

    await tab.route("**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,mp4,exe}", abort_route)
    response = await tab.goto(url, wait_until = "domcontentloaded", timeout = 15000)

    if not host_owns_url(tab.url, host):
        logger.info(f'URL {url} | Перенаправление на внешний источник, остановка загрузки: {tab.url}')
        return InvalidResponse(reason = 'external', final_url = tab.url)

    logger.info(f'URL {url} | HTTP-статус: {response.status}')

    if response.ok:
        try:
            await tab.wait_for_selector(
                'a[href], div[href], div[data-download-url]',
                state = 'attached',
                timeout = 15000,
            )
        except:
            pass

    base_url = await tab.evaluate('document.baseURI')
    if not host_owns_url(tab.url, host):
        logger.info(f'URL {url} | Перенаправление на внешний источник, остановка загрузки: {tab.url}')
        return InvalidResponse(reason = 'external', final_url = tab.url)

    return PageResponse(
        status_code = response.status,
        ok = response.ok,
        base_url = base_url,
        initial_url = url,
        final_url = tab.url,
        html = await tab.content(),
        headers = response.headers
    )


# The download marker is consumed by _with_browser_tab before get returns.
get.__annotations__ = {'url': str, 'host': str, 'return': Union[PageResponse, DownloadResponse, InvalidResponse]}
