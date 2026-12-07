import csv
from abc import ABC, abstractmethod
from collections.abc import Iterator
from functools import cached_property
from io import StringIO
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

import dns.resolver

from classes.check_company_name_response import CheckCompanyNameResponse
from classes.check_requisite_response import CheckRequisiteResponse
from classes.limited_list import LimitedList
from classes.page import Page


class _AbstractHost(ABC):
    @abstractmethod
    async def load_pages(self, depth: int = 2) -> None:
        """Обойти внутренние страницы. Главная страница считается первым уровнем."""

    @abstractmethod
    def owns_url(self, url: str) -> bool:
        """Проверить, владеет ли хост указанным URL."""

    @abstractmethod
    def pages(self, page_type: Literal["all", "internal", "external"] = "all") -> list[Page]:
        """Вернуть найденные страницы выбранного типа."""

    @property
    @abstractmethod
    def ip(self) -> str:
        """Вернуть IP-адрес хоста."""

    @property
    @abstractmethod
    def links(self) -> Iterator[str]:
        """
        Вернуть ссылки, найденные на страницах сайта компании.
        :return: Генератор ссылок
        """

    @abstractmethod
    def check_requisite(self, requisite: Literal['inn', 'ogrn']) -> CheckRequisiteResponse:
        """
        Функция для проверки указанного реквизита: ИНН или ОГРН.

        :return: Результат проверки: `Совпадает`, если какая-либо страница содержит
            указанный реквизит хоста; `Не совпадает`, если ни одна страница не содержит
            указанный реквизит, но найден другой; `Не найдено`, если на страницах хоста
            не найдено ни одного значения реквизита.
        """

    @abstractmethod
    def check_company_name(self) -> CheckCompanyNameResponse:
        """
        Функция для проверки присутствия названия компании на сайте.

        :return: Результат проверки: `Содержит`, если какая-либо страница содержит
            указанное название компании; `Не содержит`, если ни одна страница не содержит
            указанное название компании.
        """

    @abstractmethod
    def __eq__(self, other: object) -> bool: pass

    @abstractmethod
    def __hash__(self) -> int: pass

    @abstractmethod
    def __str__(self) -> str: pass

    @classmethod
    @abstractmethod
    def get_all_instances(cls) -> Iterator[Self]:
        """
        Вернуть все экземпляры класса `Host`.

        :return: Итератор экземпляров класса `Host`
        """

    @classmethod
    @abstractmethod
    def import_csv_bulk(
            cls, csv_path: str, encoding: str | None = None
    ) -> Iterator[Self]:
        """
        Импортировать данные для экземпляров класса `Host` из CSV-файла.

        :return: Итератор экземпляров класса `Host`
        """


class Host(_AbstractHost):
    _instances: list["Host"] = []

    def __init__(
            self,
            hostname: str,
            company: str = "",
            inn: str = "",
            ogrn: str = "",
            page_number_limit: int = 50
    ):
        self.hostname: str = hostname

        self.company: str = company
        self.inn: str = inn
        self.ogrn: str = ogrn

        self._pages: list[Page] = []
        self._internal_pages: LimitedList[Page] = LimitedList(page_number_limit)

        Host._instances.append(self)

    async def load_pages(self, depth: int = 2) -> None:
        if depth < 1:
            raise ValueError("Глубина поиска должна быть не меньше 1")

        root: Page = Page(f"https://{self.hostname}/", self)
        await root.load_response()

        self._pages = [root]
        self._internal_pages.clear()
        self._internal_pages.append(root)

        discovered: set[Page] = {root}
        pages_matrix: list[list[Page]] = [[root]]

        for _ in range(depth):
            for page in pages_matrix[-1]:
                print(f'Хост {self.hostname}: найдена страница {page.url}')

            if len(pages_matrix) < depth:
                pages_matrix.append([])

                for page in pages_matrix[-2]:
                    for link in page.links_in_page:
                        if self._internal_pages.limit_reached:
                            break

                        candidate = Page(link, self)

                        if candidate in discovered:
                            continue

                        discovered.add(candidate)
                        self._pages.append(candidate)

                        if candidate.is_internal:
                            await candidate.load_response()
                            self._internal_pages.append(candidate)
                            pages_matrix[-1].append(candidate)

    def pages(
            self, page_type: Literal["all", "internal", "external"] = "all"
    ) -> list[Page]:
        try:
            match page_type:
                case "all":
                    return self._pages.copy()
                case "internal":
                    return [page for page in self._pages if page.is_internal]
                case "external":
                    return [page for page in self._pages if page.is_external]
                case _:
                    raise ValueError(f"Указан неизвестный тип страниц: {page_type}")

        except Exception as e:
            print(f'Ошибка Host().pages: {e}')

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

    def check_requisite(self, requisite: Literal['inn', 'ogrn']) -> CheckRequisiteResponse:
        try:
            if requisite == 'inn' and not self.inn: raise ValueError('Не указан ИНН компании')
            if requisite == 'ogrn' and not self.ogrn: raise ValueError('Не указан ОГРН компании')

            result = CheckRequisiteResponse('', '', 'Не найден')

            # Проверка страниц на содержание ИНН или ОГРН
            for page in self.pages('internal'):
                inn_found = page.inn_found
                ogrn_found = page.ogrn_found

                if (
                        (requisite == 'inn' and inn_found == self.inn) or
                        (requisite == 'ogrn' and ogrn_found == self.ogrn)
                ):
                    return CheckRequisiteResponse(
                        inn_found if requisite == 'inn' else ogrn_found,
                        page.url,
                        'Совпадает'
                    )
                elif (
                        (requisite == 'inn' and inn_found) or
                        (requisite == 'ogrn' and ogrn_found)
                ):
                    result = CheckRequisiteResponse(
                        inn_found if requisite == 'inn' else ogrn_found,
                        page.url,
                        'Не совпадает',
                    )

            return result

        except Exception as e:
            print(f'Ошибка Host().check_requisite: {e}')


    def check_company_name(self) -> CheckCompanyNameResponse:
        for page in self._internal_pages:
            if page.contains_company_name:
                return CheckCompanyNameResponse('Содержит', page.url)

        return CheckCompanyNameResponse('Не содержит', '')

    @property
    def links(self) -> Iterator[str]:
        discovered: set[str] = set()

        for page in self.pages('internal'):
            for link in page.links_in_page:
                if link not in discovered:
                    discovered.add(link)
                    yield link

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
                    company=row[0].strip(),
                    inn=row[4].strip(),
                    ogrn=row[5].strip(),
                )
