from __future__ import annotations

import json
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

from classes.download_response import DownloadResponse
from classes.page_response import PageResponse
from classes.link import Link
from utils.find_requisites_html import find_requisites_html
from utils.get_page import get
from utils.contains_payment_rules_html import contains_payment_rules_html
from utils.contains_user_agreement_html import contains_user_agreement_html
from utils.find_ogrn_html import find_ogrn_html
from utils.find_inn_html import find_inn_html
from utils.contains_company_name_html import contains_company_name_html

if TYPE_CHECKING:
    from classes.host import Host

__all__ = ['Page']


class Page(Link):
    def __init__(self, url: str, host: Host) -> None:
        super().__init__(url, host)

    async def get(self) -> Literal['Success', 'Failure']:
        if self.is_external:
            return 'Failure'

        response: PageResponse | DownloadResponse | None = await get(self.url, self.host.hostname)

        if response is None:
            return 'Failure'

        self.save(response)
        return 'Success'

    @cached_property
    def is_file(self) -> bool:
        file_extensions = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.zip', '.rar', '.7z', '.exe')
        path = unquote(urlsplit(self.url).path).lower().rstrip('/')
        return path.endswith(file_extensions) or path.endswith('/download')

    @property
    def response(self) -> PageResponse | None:
        try:
            file = Path(self._response_path)

            if not file.exists():
                return None

            text = file.read_text(encoding = 'utf-8')
            json_obj = json.loads(text)

            return PageResponse(
                status_code = json_obj['status_code'],
                ok = json_obj['ok'],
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
                ):
                    continue

                url = urljoin(response.base_url, value)

                if urlsplit(url).scheme in {"http", "https"}:
                    result.append(url)

        except Exception as e:
            print(f'Ошибка экземпляра Page: {e}')

        return result

    @property
    def is_ok(self) -> bool:
        return self.response is not None and self.response.status_code == 200

    @cached_property
    def requisites_found(self) -> set[str]:
        try:
            return find_requisites_html(self.response.html)
        except:
            return set()

    @property
    def inn_found(self) -> set[str]:
        try:
            return find_inn_html(self.response.html)
        except:
            return set()

    @property
    def ogrn_found(self) -> set[str]:
        try:
            return find_ogrn_html(self.response.html)
        except:
            return set()

    @property
    def contains_company_name(self) -> bool:
        try:
            return contains_company_name_html(self.response.html, self.host.company)
        except:
            return False

    @property
    def contains_payment_rules(self) -> bool:
        try:
            return contains_payment_rules_html(self.response.html)
        except:
            return False

    @property
    def contains_copyright(self) -> bool:
        try:
            return '©' in self.response.html
        except:
            return False

    @property
    def contains_user_agreement(self) -> bool:
        try:
            return contains_user_agreement_html(self.response.html)
        except:
            return False

    @property
    def is_successful(self) -> bool:
        return Path(self._response_path).exists()

    def save(self, response: PageResponse) -> Literal['Success', 'Failure']:
        try:
            if not response: raise ValueError('Передан пустой ответ')
            if not isinstance(response, PageResponse): raise TypeError('Ответ не принадлежит PageResponse')

            file = Path(self._response_path)
            data = {
                'status_code': response.status_code,
                'ok': response.ok,
                'base_url': response.base_url,
                'initial_url': response.initial_url,
                'final_url': response.final_url,
                'html': response.html
            }

            file.parent.mkdir(parents = True, exist_ok = True)
            file.write_text(
                json.dumps(data, ensure_ascii = False, indent = 4),
                encoding = 'utf-8'
            )

            print(f'Ответ от страницы {self.url} сохранен в {file.resolve()}')
            return 'Success'

        except Exception as e:
            print(f'Ошибка Download().save: {e}')
            return 'Failure'
