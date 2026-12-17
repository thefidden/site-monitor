import csv
from collections import deque
from collections.abc import Iterator
from functools import cached_property
from io import StringIO
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

import utils.contains_user_agreement_html
from classes.check_company_name_response import CheckCompanyNameResponse
from classes.check_requisite_response import CheckRequisiteResponse
from classes.contains_copyright_response import ContainsCopyrightResponse
from classes.contains_payment_rules_response import ContainsPaymentRulesResponse
from classes.contains_user_agreement_response import ContainsUserAgreementResponse
from classes.dns_resolver import resolve_dns
from classes.page import Page
from classes.link import Link
from classes.download import Download

__all__ = ['Host']


class Host:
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
        self._downloads: list[Download] = []
        self._links: list[Link] = []

        Host._instances.append(self)

    async def load_links(self, max_pages: int = 50) -> None:
        root: Link = Link(f"https://{self.hostname}/", self)
        queue: deque[Link] = deque([root])
        discovered_internal: dict[Link, bool] = {}
        discovered_external: dict[Link, bool] = {}

        while len(discovered_internal) < max_pages and len(queue):
            link: Link = queue.popleft()

            if link.is_external:
                discovered_external[link] = True
                continue
            if discovered_internal.get(link):
                continue

            discovered_internal[link] = True
            page_or_download, response, result = \
                read if (read := link.read())[1] is not None \
                    else await link.get()

            if read[1] is not None:
                print(f'URL {link.url} | Использован сохранённый ответ')

            if isinstance(page_or_download, Download):
                continue

            elif isinstance(page_or_download, Page):
                page: Page = page_or_download
                candidates: dict[Link, bool] = dict.fromkeys(
                    (Link(url, self) for url in page.links_in_page), True
                )
                queue.extend(candidates)

        discovered_external.update(dict.fromkeys(filter(lambda link: link.is_external, queue), True))

        self._downloads = [Download(link.url, self) for link in discovered_internal if link.is_download]
        self._pages = [Page(link.url, self) for link in discovered_internal if link.is_page]
        self._links = list(discovered_internal) + list(discovered_external) + list(queue)

    def count_ok_pages(self) -> int:
        return sum(page.is_ok for page in self.pages)

    @property
    def pages(self) -> list[Page]:
        return self._pages

    @property
    def downloads(self) -> list[Download]:
        return self._downloads

    def links(
            self,
            selection: Literal['all', 'internal', 'external', 'ok'] = 'all'
    ) -> list[str]:
        links = [*self._pages, *self._downloads, *self._links]

        match selection:
            case 'internal':
                links = filter(lambda link: link.is_internal, links)
            case 'external':
                links = filter(lambda link: link.is_external, links)
            case 'ok':
                links = filter(lambda link: link.is_internal and link.is_ok, links)
            case 'all':
                pass
            case _:
                return []

        return list(map(lambda link: link.url, links))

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

            # Проверка страниц и документов на содержание ИНН
            for resource in (*self.pages, *self.downloads):
                try:
                    candidates: set[str] = resource.requisites_found - {self.ogrn}
                    if candidates:
                        result = CheckRequisiteResponse(
                            input_value = self.inn,
                            found_value = self.inn if self.inn in candidates else candidates.pop(),
                            evidence = resource.url,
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

            # Проверка страниц и документов на содержание ОГРН
            for resource in (*self.pages, *self.downloads):
                try:
                    candidates: set[str] = resource.requisites_found - {self.inn}
                    if candidates:
                        result = CheckRequisiteResponse(
                            input_value = self.ogrn,
                            found_value = self.ogrn if self.ogrn in candidates else candidates.pop(),
                            evidence = resource.url,
                            result = 'Совпадает' if self.ogrn in candidates else 'Не совпадает'
                        )
                        if self.ogrn in candidates:
                            return result
                except:
                    pass

            return result

        except Exception as e:
            print(f'Ошибка Host().check_ogrn: {e}')
            return CheckRequisiteResponse('Нет данных', '', '', 'Нет данных')

    @property
    def contains_company_name(self) -> CheckCompanyNameResponse:
        for page in self._pages:
            try:
                if page.contains_company_name:
                    return CheckCompanyNameResponse(self.company, 'Содержит', page.url)
            except:
                pass
        else:
            return CheckCompanyNameResponse(self.company, 'Не содержит', '')

    @property
    def contains_payment_rules(self) -> ContainsPaymentRulesResponse:
        evidences: list[str] | str = []

        for resource in (*self.pages, *self.downloads):
            try:
                if resource.contains_payment_rules:
                    evidences.append(resource.url)
            except:
                pass

        if evidences := ', '.join(evidences):
            return ContainsPaymentRulesResponse('Содержит', evidences)
        else:
            return ContainsPaymentRulesResponse('Не содержит', '')

    @property
    def contains_copyright(self) -> ContainsCopyrightResponse:
        for resource in self.pages:
            try:
                if resource.contains_copyright:
                    return ContainsCopyrightResponse('Содержит', resource.url)
            except:
                pass
        else:
            return ContainsCopyrightResponse('Не содержит', '')

    @property
    def contains_user_agreement(self) -> ContainsUserAgreementResponse:
        for resource in (*self.pages, *self.downloads):
            try:
                if resource.contains_user_agreement:
                    return ContainsUserAgreementResponse('Содержит', resource.url)
            except:
                pass
        else:
            return ContainsUserAgreementResponse('Не содержит', '')

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Host) and self.hostname == other.hostname

    def __hash__(self) -> int:
        return hash(self.hostname)

    def __str__(self) -> str:
        return self.hostname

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
