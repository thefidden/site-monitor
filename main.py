from functools import cached_property
from urllib.parse import urljoin, urlsplit, urlunsplit
from typing import Generator, Optional
from w3lib.url import canonicalize_url
from collections import deque
from bs4 import BeautifulSoup

import requests
import dns.resolver


def normalize_url(url: str, hostname: str) -> str:
    if url.startswith('/'):
        url = urljoin(hostname, url)

    parts = urlsplit(canonicalize_url(url))

    if parts.scheme == 'http':
        parts = parts._replace(scheme='https')

    return str(urlunsplit(parts))


class Page:
    def __init__(self, url: str, hostname: str) -> None:
        self.url: str = normalize_url(url, hostname)
        self.hostname: str = normalize_url(hostname, hostname)
        self._session = requests.Session()

    @cached_property
    def response(self) -> Optional[requests.Response]:
        try:
            return self._session.get(self.url, allow_redirects=True)

        except Exception as e:
            print(f'Ошибка получения ответа от {self.url}:')
            print(f'\t{e}')
            return None

    @property
    def is_external(self) -> bool:
        return urlsplit(self.url).hostname != self.hostname

    @property
    def available(self) -> bool:
        try:
            if self.response is None:
                raise ValueError(f'Отсутствует ответ от {self.url}')
            return self.response.status_code == 200

        except ValueError as e:
            print(f'Ошибка проверки доступности страницы: {self.url}')
            print(f'\t{e}')
            return False

    @property
    def html(self) -> str:
        try:
            if self.response is None:
                raise ValueError(f'Отсутствует ответ от {self.url}')

            soup = BeautifulSoup(self.response.text, 'html.parser')
            return str(soup)

        except ValueError as e:
            print(f'Ошибка получения HTML-кода страницы {self.url}')
            print(f'\t{e}')
            return False

    @property
    def links_in_page(self) -> Generator[str, None, None]:
        soup = BeautifulSoup(self.html, 'html.parser')

        for tag in (
                *soup.select('a[href]'),
                *soup.select('div[href]'),
                *soup.select('div[data-download-url]')
        ):
            if tag.has_attr('href'):
                href = tag['href'].strip()
            else:
                href = tag['data-download-url'].strip()

            if not href or href.startswith('#'): continue

            url = normalize_url(
                url=href,
                hostname=self.hostname
            )

            if urlsplit(url).scheme in {'http', 'https'}:
                yield url

    @cached_property
    def ip(self) -> Optional[str]:
        try:
            hostname = urlsplit(self.url).hostname
            answers = dns.resolver.resolve(hostname, 'A')
            return answers[0].to_text()

        except Exception as e:
            print(f'Ошибка определения IP-адреса страницы {self.url}:')
            print(f'\t{e}')


    def links_width_search(self) -> Generator[Page, None, None]:
        discovered: set[Page] = {self}
        pending = deque([self])

        while pending:
            page = pending.popleft()

            try:
                for url in page.links_in_page:
                    candidate = Page(url, self.hostname)

                    if candidate not in discovered:
                        discovered.add(candidate)

                        if not candidate.is_external:
                            pending.append(candidate)

                        yield candidate

            except Exception as e:
                print(f'Ошибка: {e}')

    def __eq__(self, other: Page) -> bool:
        if not isinstance(other, Page):
            return NotImplemented

        return (self.url, self.hostname) == (other.url, other.hostname)

    def __str__(self) -> str:
        return self.url

    def __hash__(self) -> int:
        return hash((self.url, self.hostname))


def main():
    page = Page('https://trevix.cards', 'trevix.cards')

    print(f'Страница {page.url}, IPv4 {page.ip}:')

    print(f'\t Найденные ссылки:')
    for number, link in enumerate(page.links_width_search(), start=1):
        print(f'\t{number}: {link}')


if __name__ == '__main__':
    main()
