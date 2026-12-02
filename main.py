import asyncio
from functools import cached_property
from typing import AsyncIterator, Generator, Literal, NamedTuple, Optional
from urllib.parse import urljoin, urlsplit, urlunsplit

import dns.resolver
from bs4 import BeautifulSoup
from playwright.async_api import Browser, BrowserContext, Error, async_playwright
from w3lib.url import canonicalize_url

BROWSER_CHROMIUM: Optional[Browser] = None
BROWSER_CONTEXT: Optional[BrowserContext] = None
MAX_TABS = 5
TAB_LIMIT = asyncio.Semaphore(MAX_TABS)

HOSTNAMES = (
    'trevix.cards',
    'creamflowers.com',
    'donatov.net',
    'playerok.com',
    'shop.валютикс.рф',
    'valutix.kz',
    'paytool.ru',
    'cards.chocopay.io',
    'rushb.ru',
    'likeraptoreu.com',
    'libryonix.com',
    'visualiqa.com',
    'paygames.org',
    'steambalance.cc',
    'keysforgamers.com',
    'topit.store',
    'aiventrue.com',
    'uptrader.pro',
    'newwave.travel',
    'redtixx.com'
)


def get_browser(browser: Literal['chromium']) -> Browser:
    match browser:
        case 'chromium':
            if BROWSER_CHROMIUM is None:
                raise RuntimeError('Браузер Chromium еще не запущен')
            return BROWSER_CHROMIUM

        case _:
            raise ValueError('Указано некорректное название браузера')


class RenderedResponse(NamedTuple):
    status_code: int
    text: str
    base_url: str


def normalize_url(url: str, hostname: str) -> str:
    if url.startswith('/'):
        url = urljoin(hostname, url)

    parts = urlsplit(canonicalize_url(url))

    if parts.scheme == 'http' or not parts.scheme:
        parts = parts._replace(scheme = 'https')

    return str(urlunsplit(parts))


class Host:
    def __init__(self, hostname: str):
        self.hostname: str = hostname
        self._pages: dict[str, Page] = { }

    async def pages_width_search(self, depth: int = 3) -> AsyncIterator[Page]:
        self._pages: dict[str, Page] = { }

        root: Page = Page(f'https://{self.hostname}/', self)
        discovered: set[Page] = { root }

        pages_matrix: list[list[Page]] = [[root]]
        yield root

        while pages_matrix[-1] and len(pages_matrix) < depth:
            for page in pages_matrix[-1]:
                pass

        while len(pages_matrix) < depth:
            pages_matrix.append([])

            for page in pages_matrix[-2]:
                try:
                    async for link in page.links_in_page:
                        candidate = Page(link, self)
                        self._pages[candidate.url] = candidate

                        if candidate not in discovered:
                            discovered.add(candidate)

                            if not candidate.is_external:
                                pages_matrix[-1].append(candidate)

                            yield candidate

                except Exception as e:
                    print(f'Ошибка поиска ссылок на странице {page.url}')
                    print(f'\t{e}')

    @property
    def pages(self) -> Generator[Page, None, None]:
        for page in self._pages.values():
            yield page

    @property
    def internal_pages(self) -> Generator[Page, None, None]:
        for page in self._pages.values():
            if not page.is_external:
                yield page

    @property
    def external_pages(self) -> Generator[Page, None, None]:
        for page in self._pages.values():
            if page.is_external:
                yield page

    @cached_property
    def ip(self) -> str:
        try:
            return (
                dns.resolver
                .resolve(self.hostname, 'A')
                [0]
                .to_text()
            )

        except Exception as e:
            print(f'Ошибка определения IP-адреса хоста {self.hostname}:')
            print(f'\t{e}')
            return ''

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Host) and self.hostname == other.hostname

    def __hash__(self) -> int:
        return hash(self.hostname)

    def __str__(self) -> str:
        return self.hostname


class Page:
    def __init__(self, url: str, host: Host) -> None:
        self.host: Host = host
        self.url: str = url
        self._normalize_url()
        self._response: RenderedResponse | None = None

    @property
    async def response(self) -> RenderedResponse | None:
        if self._response is not None:
            return self._response

        try:
            async with TAB_LIMIT:
                if BROWSER_CONTEXT is None:
                    raise RuntimeError('Контекст браузера еще не создан')
                tab = await BROWSER_CONTEXT.new_page()
                try:
                    response = await tab.goto(self.url)
                    if response is not None:
                        self._response = RenderedResponse(
                            status_code = response.status,
                            text = await tab.content(),
                            base_url = await tab.evaluate('document.baseURI')
                        )
                finally:
                    await tab.close()

        except Error as e:
            print(f'Ошибка получения ответа от {self.url}:')
            print(f'\t{e}')

        return self._response

    @cached_property
    def is_external(self) -> bool:
        return urlsplit(self.url).hostname != self.host.hostname

    @property
    async def available(self) -> bool:
        response = await self.response
        return response is not None and response.status_code == 200

    @property
    async def html(self) -> str:
        response = await self.response
        return response.text if response is not None else ''

    @property
    async def links_in_page(self) -> AsyncIterator[str]:
        response = await self.response

        if response is None or response.status_code != 200:
            return

        soup = BeautifulSoup(response.text, 'lxml')

        for tag in soup.select('a[href], div[href], div[data-download-url]'):
            value = (
                tag.get('href') if tag.has_attr('href')
                else tag.get('data-download-url') if tag.has_attr('data-download-url')
                else None
            )

            if (
                    not isinstance(value, str)
                    or not (value := value.strip())
                    or value.startswith('#')
            ):
                continue

            url = urljoin(response.base_url, value)

            if urlsplit(url).scheme in { 'http', 'https' }:
                yield url

    def _normalize_url(self) -> None:
        if self.url.startswith('/'):
            self.url = urljoin(f'https://{self.host.hostname}/', self.url)

        parts = urlsplit(canonicalize_url(self.url))

        if parts.scheme == 'http':
            parts = parts._replace(scheme = 'https')

        self.url = str(urlunsplit(parts))

    def __eq__(self, other: object) -> bool:
        return (
                isinstance(other, Page)
                and self.url == other.url
                and self.host == other.host
        )

    def __str__(self) -> str:
        return self.url

    def __hash__(self) -> int:
        return hash((self.url, self.host))


async def check_host(hostname: str) -> None:
    host = Host(hostname)
    ip = await asyncio.to_thread(lambda: host.ip)

    print(f'Хост {host.hostname}, IPv4 {ip}:')

    number = 0
    async for page in host.pages_width_search(depth = 2):
        number += 1
        print(f'{hostname} — {number}: {page}')

    print('\n')


async def main():
    global BROWSER_CHROMIUM, BROWSER_CONTEXT, TAB_LIMIT

    TAB_LIMIT = asyncio.Semaphore(MAX_TABS)

    async with async_playwright() as playwright:
        try:
            BROWSER_CHROMIUM = await playwright.chromium.launch(
                headless = True,
                chromium_sandbox = True,
                args = [
                    '--blink-settings=imagesEnabled=false',
                    '--autoplay-policy=document-user-activation-required'
                ]
            )
            BROWSER_CONTEXT = await BROWSER_CHROMIUM.new_context()

            async with asyncio.TaskGroup() as tasks:
                for hostname in HOSTNAMES:
                    tasks.create_task(check_host(hostname))

        finally:
            await BROWSER_CONTEXT.close()
            await BROWSER_CHROMIUM.close()

            BROWSER_CONTEXT = None
            BROWSER_CHROMIUM = None


if __name__ == '__main__':
    asyncio.run(main())
