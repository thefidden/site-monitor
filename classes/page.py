from __future__ import annotations

import json
import re
import time
import random
from abc import ABC, abstractmethod
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from playwright.async_api import Error
from w3lib.url import canonicalize_url

from classes.page_response import PageResponse
from classes.const import Const
from utils import find_requisite, contains_company_name

if TYPE_CHECKING:
    from classes.host import Host



class _AbstractPage(ABC):
    @abstractmethod
    async def load_response(self, attempts: int) -> Literal['Success', 'Failure']:
        """Загрузить ответ от страницы.

        :return: `Success`, если ответ получен, иначе `Failure`.
        """

    @property
    @abstractmethod
    def response(self) -> PageResponse | None:
        """Вернуть ответ от страницы"""

    @property
    @abstractmethod
    def is_external(self) -> bool:
        """Внешняя ли страница."""

    @property
    @abstractmethod
    def is_internal(self) -> bool:
        """Внутренняя ли страница."""

    @property
    @abstractmethod
    def links_in_page(self) -> list[str]:
        """Вернуть список ссылок, найденных внутри страницы."""

    @property
    @abstractmethod
    def inn_found(self) -> str:
        """Вернуть первый ИНН, найденный на странице по шаблону поиска реквизитов."""

    @property
    @abstractmethod
    def ogrn_found(self) -> str:
        """Вернуть первый ОГРН, найденный на странице по шаблону поиска реквизитов."""

    @property
    @abstractmethod
    def contains_company_name(self) -> bool: pass

    @abstractmethod
    def _normalize_url(self) -> None:
        """Нормализация URL страницы."""

    @abstractmethod
    def _save_response(self, response: PageResponse) -> None: pass

    @property
    @abstractmethod
    def _response_path(self) -> str: pass

    @abstractmethod
    def __eq__(self, other: object) -> bool: pass

    @abstractmethod
    def __str__(self) -> str: pass

    @abstractmethod
    def __hash__(self) -> int: pass


class Page(_AbstractPage):
    def __init__(self, url: str, host: Host) -> None:
        self.host = host
        self.url = url

        self._normalize_url()

    async def load_response(self, attempts: int = 5) -> Literal['Success', 'Failure']:
        if self.is_external:
            return 'Failure'

        if self.response is not None:
            return 'Success'

        try:
            async with Const.TAB_LIMIT:
                if Const.BROWSER_CONTEXT is None:
                    raise RuntimeError("Контекст браузера еще не создан")

                for attempt in range(5):
                    print(f'Получение ответа от {self.url} | Попытка {attempt}')

                    try:
                        tab = await Const.BROWSER_CONTEXT.new_page()
                        await tab.route(
                            "**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,mp4}",
                            lambda route: route.abort(),
                        )
                        response = await tab.goto(self.url, wait_until="domcontentloaded", timeout=15000)

                        if response is not None:
                            page_response = PageResponse(
                                status_code=response.status,
                                base_url=await tab.evaluate("document.baseURI"),
                                url=response.url,
                                html=await tab.content()
                            )

                            if page_response.status_code == 200 and self.host.owns_url(page_response.url):
                                self._save_response(page_response)

                            return 'Success'

                    finally:
                        await tab.close()

                else:
                    print(f'Не удалось получить ответ от {self.url} за {attempts} попыток')
                    sleep_time = random.randint(15, 20)
                    time.sleep(sleep_time)
                    return await self.load_response()

        except Error as e:
            print(f"Ошибка получения ответа от {self.url}:")
            print(f"\t{e}")

        return 'Failure'

    @cached_property
    def is_external(self) -> bool:
        return not self.host.owns_url(self.url)

    @cached_property
    def is_internal(self) -> bool:
        return not self.is_external

    @property
    def response(self) -> PageResponse | None:
        try:
            file = Path(self._response_path)

            if not file.exists():
                return None

            text = file.read_text(encoding='utf-8')
            json_obj = json.loads(text)

            return PageResponse(
                status_code=json_obj['status_code'],
                base_url=json_obj['base_url'],
                url=json_obj['url'],
                html=json_obj['html']
            )

        except Exception as e:
            print(f'Ошибка Page().response: {e}')
            return None

    @property
    def links_in_page(self) -> list[str]:
        result: list[str] = []

        try:
            if (
                    self.response is None
                    or self.response.status_code != 200
                    or not self.host.owns_url(self.response.url)
            ):
                return []

            soup = BeautifulSoup(self.response.html, "lxml")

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

                url = urljoin(self.response.base_url, value)

                if urlsplit(url).scheme in {"http", "https"}:
                    result.append(url)

        except Exception as e:
            print(f'Ошибка экземпляра Page: {e}')

        return result

    @property
    def inn_found(self) -> str:
        return find_requisite(self.response.html, 'inn')

    @property
    def ogrn_found(self) -> str:
        return find_requisite(self.response.html, 'ogrn')

    @property
    def contains_company_name(self) -> bool:
        return contains_company_name(self.response.html, self.host.company)

    def _normalize_url(self) -> None:
        if self.url.startswith("/"):
            self.url = urljoin(f"https://{self.host.hostname}/", self.url)

        parts = urlsplit(canonicalize_url(self.url))

        if parts.scheme == "http":
            parts = parts._replace(scheme="https")

        self.url = str(urlunsplit(parts))

    def _save_response(self, response: PageResponse) -> None:
        try:
            if not response:
                raise ValueError('Ответ от страницы предварительно не загружен')

            response = response
            response_path = self._response_path
            data = {
                'status_code': response.status_code,
                'base_url': response.base_url,
                'url': response.url,
                'html': response.html
            }

            print(f'Сохранение ответа от {self.url} в {response_path}')

            Path(response_path).parent.mkdir(parents=True, exist_ok=True)
            Path(response_path).write_text(
                json.dumps(data, ensure_ascii=False, indent=4),
                encoding='utf-8'
            )

            print(f'Ответ от страницы {self.url} сохранен в {response_path}')

        except Exception as e:
            print(f'Ошибка сохранения ответа от страницы {self.url}:')
            print(f'\t{e}')
            return None

    @property
    def _response_path(self) -> str:
        name = self.url.replace(":", "-")

        while '//' in name:
            name = name.replace('//', '/')

        name = name.replace('/', '-')
        name = re.sub(r'[<>"\\|?*]', lambda match: f"%{ord(match[0]):02X}", name)
        path = Path("response", self.host.hostname, f"{name}.json")

        return str(path.resolve())

    def __eq__(self, other: object) -> bool:
        return (
                isinstance(other, Page)
                and self.url == other.url
                and self.host == other.host
        )

    def __str__(self) -> str:
        return self.url

    def __hash__(self) -> int:
        return hash(self.url)
