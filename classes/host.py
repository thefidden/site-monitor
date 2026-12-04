import csv
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Iterator
from functools import cached_property
from io import StringIO
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

import dns.resolver

from classes.page import Page


class _AbstractHost(ABC):
    hostname: str

    @abstractmethod
    def search_pages(self, depth: int = 2) -> AsyncIterator[Page]:
        """Обойти внутренние страницы. Главная страница считается первым уровнем."""

    @abstractmethod
    def owns_url(self, url: str) -> bool: pass

    @abstractmethod
    def pages(self, page_type: Literal["All", "Internal", "External"] = "All") -> list[Page]:
        """Вернуть найденные страницы выбранного типа."""

    @property
    @abstractmethod
    def ip(self) -> str: pass

    @abstractmethod
    def __eq__(self, other: object) -> bool: pass

    @abstractmethod
    def __hash__(self) -> int: pass

    @abstractmethod
    def __str__(self) -> str: pass

    @classmethod
    @abstractmethod
    def get_all_instances(cls) -> Iterator[Self]: pass

    @classmethod
    @abstractmethod
    def import_csv_bulk(
            cls, csv_path: str, encoding: str | None = None
    ) -> Iterator[Self]:
        pass


class Host(_AbstractHost):
    _instances: list["Host"] = []

    def __init__(
            self,
            hostname: str,
            company_trusted: str = "",
            inn_trusted: str = "",
            ogrn_trusted: str = "",
    ):
        self.hostname: str = hostname

        self.company_trusted: str = company_trusted
        self.inn_trusted: str = inn_trusted
        self.ogrn_trusted: str = ogrn_trusted

        self._pages: list[Page] = []

        Host._instances.append(self)

    async def search_pages(self, depth: int = 2) -> AsyncIterator[Page]:
        if depth < 1:
            raise ValueError("Глубина поиска должна быть не меньше 1")

        root: Page = Page(f"https://{self.hostname}/", self)
        self._pages = [root]

        discovered: set[Page] = {root}
        pages_matrix: list[list[Page]] = [[root]]

        for _ in range(depth):
            for page in pages_matrix[-1]:
                yield page

            if len(pages_matrix) < depth:
                pages_matrix.append([])

                for page in pages_matrix[-2]:
                    for link in (await page.links_in_page):
                        candidate = Page(link, self)

                        if candidate in discovered:
                            continue

                        discovered.add(candidate)
                        self._pages.append(candidate)

                        if candidate.is_internal:
                            pages_matrix[-1].append(candidate)

    def pages(
            self, page_type: Literal["All", "Internal", "External"] = "All"
    ) -> list[Page]:
        match page_type:
            case "All":
                return self._pages.copy()
            case "Internal":
                return [page for page in self._pages if page.is_internal]
            case "External":
                return [page for page in self._pages if page.is_external]
        raise ValueError(f"Неизвестный тип страниц: {page_type}")

    @cached_property
    def ip(self) -> str:
        try:
            return dns.resolver.resolve(self.hostname, "A")[0].to_text()

        except Exception as e:
            print(f"Ошибка определения IP-адреса хоста {self.hostname}:")
            print(f"\t{e}")
            return ""

    @cached_property
    def _hostname_ascii(self) -> str:
        return self.hostname.encode("idna").decode("ascii").lower().removeprefix("www.")

    def owns_url(self, url: str) -> bool:
        hostname = urlsplit(url).hostname or ""
        return hostname.encode("idna").decode("ascii").removeprefix("www.") == self._hostname_ascii

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Host) and self.hostname == other.hostname

    def __hash__(self) -> int:
        return hash(self.hostname)

    def __str__(self) -> str:
        return self.hostname

    @classmethod
    def get_all_instances(cls) -> Iterator[Self]:
        for host in cls._instances:
            if isinstance(host, cls):
                yield host

    @classmethod
    def import_csv_bulk(
            cls, csv_path: str, encoding: str | None = None
    ) -> Iterator[Self]:
        path = Path(csv_path)

        try:
            content = path.read_text(encoding=encoding or "utf-8-sig")

        except UnicodeDecodeError:
            if encoding is not None:
                raise
            content = path.read_text(encoding="cp1251")

        reader = csv.reader(StringIO(content))
        next(reader, None)

        for row in reader:
            if row:
                yield cls(
                    hostname=row[1].strip(),
                    company_trusted=row[0].strip(),
                    inn_trusted=row[4].strip(),
                    ogrn_trusted=row[5].strip(),
                )
