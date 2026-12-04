from __future__ import annotations

import asyncio
import re
from abc import ABC, abstractmethod
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from playwright.async_api import BrowserContext, Error
from w3lib.url import canonicalize_url

from classes.page_response import PageResponse
from requisite_search import find_requisite

if TYPE_CHECKING:
    from classes.host import _AbstractHost

BROWSER_CONTEXT: BrowserContext | None = None
MAX_TABS = 5
TAB_LIMIT = asyncio.Semaphore(MAX_TABS)


class _AbstractPage(ABC):
    @abstractmethod
    async def load_response(self) -> Literal['Success', 'Failure']: pass

    @property
    @abstractmethod
    def is_external(self) -> bool: pass

    @property
    @abstractmethod
    def is_internal(self) -> bool: pass

    @property
    @abstractmethod
    def response(self) -> PageResponse | None: pass

    @property
    @abstractmethod
    async def status_code(self) -> int | None: pass

    @property
    @abstractmethod
    def html(self) -> str: pass

    @property
    @abstractmethod
    async def links_in_page(self) -> list[str]: pass

    @abstractmethod
    def _normalize_url(self) -> None: pass

    @abstractmethod
    def _save_html(self, html: str) -> str | None: pass

    @abstractmethod
    def __eq__(self, other: object) -> bool: pass

    @abstractmethod
    def __str__(self) -> str: pass

    @abstractmethod
    def __hash__(self) -> int: pass


class Page(_AbstractPage):
    def __init__(self, url: str, host: _AbstractHost) -> None:
        self.host = host
        self.url = url

        self._response: PageResponse | None = None
        self._html_path: Path | None = None

        self._normalize_url()

    async def load_response(self) -> Literal['Success', 'Failure']:
        """
        Загрузить ответ от страницы.

        :return: Статус ответа. `Success`, если получен успешный ответ. `Failure`, если получен безуспешный ответ.
        """

        if self._response is not None:
            return 'Success'

        try:
            async with TAB_LIMIT:
                if BROWSER_CONTEXT is None:
                    raise RuntimeError("Контекст браузера еще не создан")

                tab = await BROWSER_CONTEXT.new_page()
                try:
                    await tab.route(
                        "**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,mp4}",
                        lambda route: route.abort(),
                    )
                    response = await tab.goto(self.url, wait_until="domcontentloaded", timeout=15000)

                    if response is not None:
                        page_response = PageResponse(
                            status_code=response.status,
                            base_url=await tab.evaluate("document.baseURI"),
                            url=response.url
                        )
                        if page_response.status_code == 200 and self.host.owns_url(page_response.url):
                            self._save_html(await tab.content())
                        self._response = page_response
                        return 'Success'

                finally:
                    await tab.close()

        except Error as e:
            print(f"Ошибка получения ответа от {self.url}:")
            print(f"\t{e}")

        return 'Failure'

    @cached_property
    def is_external(self) -> bool:
        """Внешняя ли станица"""

        return not self.host.owns_url(self.url)

    @cached_property
    def is_internal(self) -> bool:
        """Внутренняя ли страница"""

        return not self.is_external

    @property
    def response(self) -> PageResponse | None:
        return self._response

    @property
    async def status_code(self) -> int | None:
        """Код статуса страницы"""

        if self._response is None:
            await self.load_response()
        return self._response.status_code if self._response is not None else None

    @property
    async def html(self) -> str:
        """Содержимое сохранённого файла."""
        if self._html_path is None:
            await self.load_response()

        try:
            return self._html_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as e:
            print(f'Ошибка Page().html: {e}')
            return ""

    @property
    async def links_in_page(self) -> list[str]:
        """
        Ссылки, найденные внутри страницы.
        :return: Список ссылок внутри страницы
        """

        result: list[str] = []

        try:
            if self._response is None:
                await self.load_response()

            if (
                    self._response is None
                    or self._response.status_code != 200
                    or not self.host.owns_url(self._response.url)
            ):
                return []

            soup = BeautifulSoup(self.html, "lxml")

            for tag in soup.select("a[href], div[href], div[data-download-url]"):
                value = (
                    tag.get("href") if tag.has_attr("href")
                    else tag.get("data-download-url") if tag.has_attr("data-download-url")
                    else None
                )

                if (
                        not isinstance(value, str)
                        or not (value := value.strip())
                        or value.startswith("#")
                ):
                    continue

                url = urljoin(self._response.base_url, value)

                if urlsplit(url).scheme in {"http", "https"}:
                    result.append(url)

        except Exception as e:
            print(f'Ошибка экземпляра Page: {e}')

        return result

    def _normalize_url(self) -> None:
        """Нормализация URL страницы"""

        if self.url.startswith("/"):
            self.url = urljoin(f"https://{self.host.hostname}/", self.url)

        parts = urlsplit(canonicalize_url(self.url))

        if parts.scheme == "http":
            parts = parts._replace(scheme="https")

        self.url = str(urlunsplit(parts))

    def _save_html(self, html: str) -> str | None:
        """
        Сохранение HTML-кода страницы в файл

        :param html: HTML-код страницы для сохранения
        :return: Абсолютный путь к файлу
        """

        name = self.url.replace(":", "-")

        while '//' in name:
            name = name.replace('//', '/')

        name = name.replace('/', '-')
        name = re.sub(r'[<>"\\|?*]', lambda match: f"%{ord(match[0]):02X}", name)
        path = Path("html", self.host.hostname, f"{name}.html")

        try:
            print(f'Сохранение страницы {self.url} в {path}')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(html, encoding="utf-8")

            print(f'Страница {self.url} успешно сохранена в {path}')

            self._html_path = path.resolve()
            return str(self._html_path)

        except Exception as e:
            print(f'Ошибка сохранения страницы {self.url}:')
            print(f'\t{e}')
            return None

    @property
    async def inn_found(self) -> str:
        return find_requisite(await self.html, 'INN')

    @property
    async def ogrn_found(self) -> str:
        return find_requisite(await self.html, 'OGRN')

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
