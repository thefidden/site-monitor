import csv
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Iterator
from functools import cached_property
from io import StringIO
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from fake_useragent import UserAgent
from playwright.async_api import Browser, async_playwright, BrowserContext
from itertools import cycle

from classes.check_company_name_response import CheckCompanyNameResponse
from classes.contains_copyright import ContainsCopyrightResponse
from classes.contains_payment_rules import ContainsPaymentRulesResponse
from classes.check_requisite_response import CheckRequisiteResponse
from classes.dns_resolver import resolve_dns
from classes.page import Page
from classes.const import Const

__all__ = ['Host']


class _AbstractHost(ABC):
    @abstractmethod
    async def load_pages(self) -> None:
        """Обойти и загрузить внутренние страницы. Главная страница считается первым уровнем."""

    @abstractmethod
    def owns_url(self, url: str) -> bool:
        """Проверить, владеет ли хост указанным URL."""

    @abstractmethod
    def pages(self, page_type: Literal["all", "internal", "external"] = "all") -> list[Page]:
        """Вернуть найденные страницы выбранного типа."""

    @abstractmethod
    def resolve_dns(self) -> None:
        """Вернуть IP-адрес хоста."""

    @property
    @abstractmethod
    def links(self) -> Iterator[str]:
        """
        Вернуть ссылки, найденные на страницах сайта компании.
        :return: Генератор ссылок
        """

    @abstractmethod
    def check_inn(self) -> CheckRequisiteResponse:
        """
        Функция для проверки ИНН.

        :return: Результат проверки: `Совпадает`, если какая-либо страница содержит
            указанный реквизит хоста; `Не совпадает`, если ни одна страница не содержит
            указанный реквизит, но найден другой; `Не найдено`, если на страницах хоста
            не найдено ни одного значения реквизита.
        """

    @abstractmethod
    def check_ogrn(self) -> CheckRequisiteResponse:
        """
        Функция для проверки ОГРН.

        :return: Результат проверки: `Совпадает`, если какая-либо страница содержит
            указанный реквизит хоста; `Не совпадает`, если ни одна страница не содержит
            указанный реквизит, но найден другой; `Не найдено`, если на страницах хоста
            не найдено ни одного значения реквизита.
        """

    @abstractmethod
    def contains_company_name(self) -> CheckCompanyNameResponse:
        """
        Функция для проверки присутствия названия компании на сайте.

        :return: Результат проверки: `Содержит`, если какая-либо страница содержит
            указанное название компании; `Не содержит`, если ни одна страница не содержит
            указанное название компании.
        """

    @abstractmethod
    def contains_payment_rules(self) -> CheckCompanyNameResponse:
        """
        Функция для проверки присутствия правил оплаты на сайте.

        :return: Результат проверки: `Содержит`, если какая-либо страница содержит
            правила оплаты; `Не содержит`, если ни одна страница не содержит
            правила оплаты.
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
            inn: str | Literal['Нет данных'] = "",
            ogrn: str | Literal['Нет данных'] = ""
    ):
        self.hostname: str = hostname

        self.company: str = company
        self.inn: str = inn
        self.ogrn: str = ogrn
        self.ip: str = ''

        self._pages: list[Page] = []
        self._internal_pages: list[Page] = []

        Host._instances.append(self)

    async def load_pages(self, max_pages: int = 50) -> None:
        root: Page = Page(f"https://{self.hostname}/", self)
        queue: deque[Page] = deque([root])
        discovered_internal: dict[Page, bool] = {}
        discovered_external: dict[Page, bool] = {}

        while len(discovered_internal) < max_pages and len(queue):
            page = queue.popleft()

            if page.is_external:
                discovered_external[page] = True
            if page.is_external or discovered_internal.get(page) or discovered_external.get(page) or page.is_file:
                continue

            discovered_internal[page] = True
            await page.get()

            candidates: dict[Page, bool] = dict.fromkeys((Page(link, self) for link in page.links_in_page), True)
            queue.extend(candidates)

        discovered_external.update(dict.fromkeys(filter(lambda page: page.is_external, queue), True))

        self._internal_pages = list(discovered_internal)[:max_pages]
        self._pages = self._internal_pages + list(discovered_external)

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

    async def resolve_dns(self) -> None:
        print(f'Определение IPv4 хоста {self.hostname}')
        self.ip = await resolve_dns(self.hostname)
        if not self.ip:
            print(f'Не удалось определить IPv4 хоста {self.hostname}')

    @cached_property
    def _hostname_ascii(self) -> str:
        return self.hostname.encode("idna").decode("ascii").lower().removeprefix("www.")

    def owns_url(self, url: str) -> bool:
        hostname = urlsplit(url).hostname or ""
        return hostname.encode("idna").decode("ascii").removeprefix("www.") == self._hostname_ascii

    def check_inn(self) -> CheckRequisiteResponse:
        try:
            if not self.inn:
                raise ValueError(f'Хосту {self.hostname} не присвоен ИНН')
            elif self.inn.lower() == 'нет данных':
                return CheckRequisiteResponse('Нет данных', '', '', 'Нет данных')

            result = CheckRequisiteResponse(self.inn, '', '', 'Не найден')

            # Проверка страниц на содержание ИНН
            for page in filter(lambda page: not page.is_file, self.pages('internal')):
                try:
                    candidates: set[str] = page.inn_found - {self.ogrn}
                    if candidates:
                        result = CheckRequisiteResponse(
                            input_value = self.inn,
                            found_value = self.inn if self.inn in candidates else candidates.pop(),
                            evidence = page.final_url,
                            result = 'Совпадает' if self.inn in candidates else 'Не совпадает'
                        )
                        if self.inn in candidates:
                            return result
                except:
                    pass

            return result

        except Exception as e:
            print(f'Ошибка Host().check_inn: {e}')

    def check_ogrn(self) -> CheckRequisiteResponse:
        try:
            if not self.ogrn:
                raise ValueError(f'Хосту {self.hostname} не присвоен ОГРН')
            elif self.ogrn.lower() == 'нет данных':
                return CheckRequisiteResponse('Нет данных', '', '', 'Нет данных')

            result = CheckRequisiteResponse(self.ogrn, '', '', 'Не найден')

            # Проверка страниц на содержание ОГРН
            for page in filter(lambda page: not page.is_file, self.pages('internal')):
                try:
                    candidates: set[str] = page.ogrn_found - {self.inn}
                    if candidates:
                        result = CheckRequisiteResponse(
                            input_value = self.ogrn,
                            found_value = self.ogrn if self.ogrn in candidates else candidates.pop(),
                            evidence = page.final_url,
                            result = 'Совпадает' if self.ogrn in candidates else 'Не совпадает'
                        )
                        if self.ogrn in candidates:
                            return result
                except:
                    pass

            return result

        except Exception as e:
            print(f'Ошибка Host().check_ogrn: {e}')

    @property
    def contains_company_name(self) -> CheckCompanyNameResponse:
        for page in self._internal_pages:
            try:
                if page.contains_company_name:
                    return CheckCompanyNameResponse('Содержит', page.url)
            except:
                pass
        else:
            return CheckCompanyNameResponse('Не содержит', '')

    @property
    def contains_payment_rules(self) -> ContainsPaymentRulesResponse:
        evidences: list[str] | str = []

        for page in self._internal_pages:
            try:
                if page.contains_payment_rules:
                    evidences.append(page.url)
            except:
                pass

        if evidences := ', '.join(evidences):
            return ContainsPaymentRulesResponse('Содержит', evidences)
        else:
            return ContainsPaymentRulesResponse('Не содержит', '')

    @property
    def contains_copyright(self) -> ContainsCopyrightResponse:
        for page in self._internal_pages:
            try:
                if page.contains_copyright:
                    return ContainsCopyrightResponse('Содержит', page.url)
            except:
                pass
        else:
            return ContainsCopyrightResponse('Не содержит', '')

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
            content = path.read_text(encoding = encoding or "utf-8-sig")

        except UnicodeDecodeError:
            if encoding is not None:
                raise
            content = path.read_text(encoding = "cp1251")

        reader = csv.reader(StringIO(content))
        next(reader, None)

        for row in reader:
            if row:
                yield cls(
                    hostname = row[1].strip(),
                    company = row[0].strip(),
                    inn = row[4].strip(),
                    ogrn = row[5].strip(),
                )
