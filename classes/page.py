from __future__ import annotations

import json
from abc import ABC, abstractmethod
from functools import cached_property
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from w3lib.url import canonicalize_url

from classes.page_response import GetResponse
from utils.request_page import get
from utils.utils import find_requisite, contains_company_name, contains_payment_rules

if TYPE_CHECKING:
    from classes.host import Host

__all__ = ['Page']


class _AbstractPage(ABC):
    @abstractmethod
    async def get(self) -> Literal['Success', 'Failure']:
        """Загрузить ответ от страницы.

        :return: `Success`, если ответ получен, иначе `Failure`.
        """

    @property
    @abstractmethod
    def response(self) -> GetResponse | None:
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
    def contains_company_name(self) -> bool:
        """Определить наличие названия компании на сайте"""

    @property
    @abstractmethod
    def contains_payment_rules(self) -> bool:
        """Определить наличие правил оплаты на сайте"""

    @abstractmethod
    def _normalize_url(self) -> None:
        """Нормализация URL страницы."""

    @abstractmethod
    def _save_response(self, response: GetResponse) -> None: pass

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

    async def get(self) -> Literal['Success', 'Failure']:
        if self.is_external:
            return 'Failure'

        response: GetResponse | None = await get(self.url, self.host.hostname)

        if response is None:
            return 'Failure'

        self._save_response(response)
        return 'Success'

    async def head(self) -> Literal['Success', 'Failure']:
        pass

    @cached_property
    def is_external(self) -> bool:
        return not self.host.owns_url(self.url)

    @cached_property
    def is_internal(self) -> bool:
        return not self.is_external

    @cached_property
    def is_file(self) -> bool:
        file_extensions = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.zip', '.rar', '.7z', '.exe')
        path = unquote(urlsplit(self.url).path).lower().rstrip('/')
        return path.endswith(file_extensions) or path.endswith('/download')

    @property
    def response(self) -> GetResponse | None:
        try:
            file = Path(self._response_path)

            if not file.exists():
                return None

            text = file.read_text(encoding = 'utf-8')
            json_obj = json.loads(text)

            return GetResponse(
                status_code = json_obj['status_code'],
                base_url = json_obj['base_url'],
                initial_url = json_obj['initial_url'],
                final_url = json_obj['final_url'],
                html = json_obj['html']
            )

        except Exception as e:
            print(f'Ошибка Page().response: {e}')
            return None

    @property
    def links_in_page(self) -> list[str]:
        result: list[str] = []

        try:
            response = self.response
            if (
                    response is None
                    or response.status_code != 200
                    or not self.host.owns_url(response.final_url)
            ):
                return []

            soup = BeautifulSoup(response.html, "lxml")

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

                url = urljoin(response.base_url, value)

                if urlsplit(url).scheme in {"http", "https"}:
                    result.append(url)

        except Exception as e:
            print(f'Ошибка экземпляра Page: {e}')

        return result

    @property
    def inn_found(self) -> set[str]:
        try:
            return find_requisite(self.response.html, 'inn')
        except Exception as e:
            return set()

    @property
    def ogrn_found(self) -> set[str]:
        try:
            return find_requisite(self.response.html, 'ogrn')
        except Exception as e:
            return set()

    @property
    def contains_company_name(self) -> bool:
        try:
            return contains_company_name(self.response.html, self.host.company)
        except Exception as e:
            # print(f'Ошибка Page().contains_company_name: {e}')
            return False

    @property
    def contains_payment_rules(self) -> bool:
        try:
            return contains_payment_rules(self.response.html)
        except Exception as e:
            # print(f'Ошибка Page().contains_payment_rules: {e}')
            return False

    @property
    def contains_copyright(self) -> bool:
        try:
            return '©' in self.response.html
        except:
            return False

    @property
    def is_valid(self) -> bool:
        return (
                self.response is not None
                and self.response.status_code not in {400, 404}
        )

    def _normalize_url(self) -> None:
        if self.url.startswith("/"):
            self.url = urljoin(f"https://{self.host.hostname}/", self.url)

        parts = urlsplit(canonicalize_url(self.url))

        if parts.scheme == "http":
            parts = parts._replace(scheme = "https")

        self.url = str(urlunsplit(parts))

    def _save_response(self, response: GetResponse) -> None:
        try:
            if not response:
                raise ValueError('Ответ от страницы предварительно не загружен')

            response_path = self._response_path
            data = {
                'status_code': response.status_code,
                'base_url': response.base_url,
                'initial_url': response.initial_url,
                'final_url': response.final_url,
                'html': response.html
            }

            print(f'Сохранение ответа от {self.url} в {response_path}')

            Path(response_path).parent.mkdir(parents = True, exist_ok = True)
            Path(response_path).write_text(
                json.dumps(data, ensure_ascii = False, indent = 4),
                encoding = 'utf-8'
            )

            print(f'Ответ от страницы {self.url} сохранен в {response_path}')

        except Exception as e:
            print(f'Ошибка сохранения ответа от страницы {self.url}:')
            print(f'\t{e}')
            return None

    @property
    def _response_path(self) -> str:
        url_hash = sha256(self.url.encode("utf-8")).hexdigest()
        path = Path("response", self.host.hostname, f"{url_hash}.json")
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
