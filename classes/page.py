from __future__ import annotations
import logging
from typing import Optional, Union

import json
from collections import deque
from functools import cached_property
from typing import TYPE_CHECKING, Literal
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from bs4.element import Tag

import const
from const import *
from classes.response.download_response import DownloadResponse
from classes.response.invalid_response import InvalidResponse
from classes.link import Link
from classes.response.page_response import PageResponse
from utils.contains_company_name import contains_company_name_html
from utils.contains_payment_rules import contains_payment_rules_html
from utils.contains_user_agreement import contains_user_agreement_html
from utils.find_requisites import find_requisites_html
from utils.get_link import get

logger = logging.getLogger('logger.' + __name__)

if TYPE_CHECKING:
    from classes.host import Host

__all__ = ['Page']


class Page(Link):
    def __init__(self, url: str, host: Host) -> None:
        super().__init__(url, host)

    async def get(self) -> Literal['Success', 'Failure']:
        if self.is_external:
            return 'Failure'

        response: Union[PageResponse, DownloadResponse, InvalidResponse] \
            = await get(self.url, self.host.hostname)

        if not isinstance(response, PageResponse):
            return 'Failure'

        self.save(response)
        return 'Success'

    @property
    def response(self) -> Optional[PageResponse]:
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
            logger.error(f'Ошибка Page().response: {e}')
            return None

    @property
    def links_in_page_unidirectional(self) -> list[str]:
        result: list[str] = []

        response = self.response
        if response is None or not response.ok or not self.host.owns_url(response.final_url):
            return []

        soup = BeautifulSoup(response.html, "lxml")

        for selector in self.host.css_selector_blacklist:
            for item in soup.select(selector):
                item.decompose()

        for tag in soup.select("a[href], div[href], div[data-download-url]"):
            value = tag.get("href") if tag.has_attr("href") \
                else tag.get("data-download-url") if tag.has_attr("data-download-url") \
                else None

            if not isinstance(value, str) or not (value := value.strip()):
                continue

            url = urljoin(response.base_url, value)

            if urlsplit(url).scheme in {"http", "https"}:
                result.append(url)

        return result

    @property
    def links_in_page_bidirectional(self) -> list[str]:
        result: list[str] = []

        response = self.response
        if response is None or not response.ok or not self.host.owns_url(response.final_url):
            return []

        soup = BeautifulSoup(response.html, "lxml")

        for selector in self.host.css_selector_blacklist * const.WITH_CSS_SELECTOR_BLACKLIST:
            for item in soup.select(selector):
                if (href := item.attrs.get('href', None)) is not None:
                    logger.info(f'URL {Link(href, self.host).url} | Пропуск CSS-селектора из черного списка')
                item.decompose()

        tags: deque[Tag] = deque(soup.select("a[href], div[href], div[data-download-url]"))
        popleft = True

        while tags:
            tag = tags.popleft() if popleft else tags.pop()

            value = tag.get("href") if tag.has_attr("href") \
                else tag.get("data-download-url") if tag.has_attr("data-download-url") \
                else None

            if not isinstance(value, str) or not (value := value.strip()):
                continue

            url = urljoin(response.base_url, value)

            if urlsplit(url).scheme in {"http", "https"}:
                result.append(url)
                popleft = not popleft

        return result

    @property
    def is_external(self) -> bool:
        return not self.host.owns_url(self.url) or \
            not self.host.owns_url(self.response.final_url)

    @property
    def is_internal(self) -> bool:
        return self.host.owns_url(self.url) and \
            self.host.owns_url(self.response.final_url)

    @property
    def is_ok(self) -> bool:
        return self.response is not None and self.response.ok

    @property
    def requisites_found(self) -> set[str]:
        try:
            return find_requisites_html(self.response.html)
        except:
            return set()

    @property
    def contains_company_name(self) -> bool:
        try:
            return contains_company_name_html(self.response.html, self.host.company)
        except:
            return False

    @property
    def contains_payment_rules(self) -> tuple[bool, int]:
        try:
            return contains_payment_rules_html(self.response.html, self.url)
        except:
            return False, 0

    @property
    def contains_copyright(self) -> bool:
        try:
            return '©' in self.response.html
        except:
            return False

    @property
    def contains_user_agreement(self) -> tuple[bool, int]:
        try:
            return contains_user_agreement_html(self.response.html, self.url)
        except:
            return False, 0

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
                'html': response.html,
                'headers': response.headers
            }

            file.parent.mkdir(parents = True, exist_ok = True)
            file.write_text(
                json.dumps(data, ensure_ascii = False, indent = 4),
                encoding = 'utf-8'
            )

            logger.info(f'Ответ от страницы {self.url} сохранен в {file.resolve()}')
            return 'Success'

        except Exception as e:
            logger.error(f'Ошибка Page().save: {e}')
            return 'Failure'
