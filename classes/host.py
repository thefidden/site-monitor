import csv
import logging
from collections import deque
from datetime import date
from datetime import datetime
from io import StringIO
from typing import Optional, Union
from urllib.parse import urlsplit
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import const
from classes.download import Download
from classes.link import Link
from classes.page import Page
from classes.response.download_response import DownloadResponse
from classes.response.invalid_response import InvalidResponse
from classes.result.contains_company_name_result import ContainsCompanyNameResponse
from classes.result.contains_copyright_result import ContainsCopyrightResponse
from classes.result.contains_payment_rules_result import ContainsPaymentRulesResponse
from classes.result.contains_user_agreement_result import ContainsUserAgreementResponse
from classes.result.find_requisite_result import FindRequisiteResponse
from const import *
from utils.dns.resolve_dns_asyncresolver import resolve as resolve_with_dns_asyncresolver
from utils.dns.resolve_dns_socket import resolve as resolve_with_socket
from utils.domain_registry_date.get_rdap import get as get_domain_registry_date_rdap
from utils.domain_registry_date.get_whois import get as get_domain_registry_date_whois
from utils.domain_registry_date.get_whois_ru import get as get_domain_registry_date_whois_ru

__all__ = ['Host']

from classes.response.page_response import PageResponse
from utils.css_selector_blacklist import get_host_blacklist

logger = logging.getLogger('logger.' + __name__)


class Host:
    _instances: dict["Host", bool] = {}

    def __init__(
            self,
            hostname: str,
            company: str = "",
            inn: Union[str, Literal['Нет данных']] = "",
            ogrn: Union[str, Literal['Нет данных']] = ""
    ):
        self.hostname: str = hostname

        self.company: str = company
        self.inn: str = inn
        self.ogrn: str = ogrn
        self.ip: str = ''
        self.registry_date: Optional[date] = None

        self._pages: list[Page] = []
        self._downloads: list[Download] = []
        self._links: list[Link] = []
        self._outcomes: dict[str, Union[PageResponse, DownloadResponse, InvalidResponse]] = {}

        Host._instances[self] = True

    async def load_links(self) -> None:
        root: Link = Link(f"https://{self.hostname}/", self)
        queue: deque[Link] = deque([root])

        discovered: dict[Link, bool] = {}
        counter = 0

        while counter < const.MAX_LINKS_PER_WEBSITE and len(queue):
            link: Union[Link, Page, Download] = queue.popleft()
            response: Union[PageResponse, DownloadResponse, InvalidResponse]
            status: Literal['Success', 'Failure']

            if discovered.get(link, None) is not None:
                continue

            link, response, status = \
                read if (read := link.read())[1] is not None and const.WITH_SAVED_DATA \
                    else await link.get()

            if response is not None:
                self._outcomes[link.url] = response

            discovered[link] = True
            counter += isinstance(link, Page | Download)

            if isinstance(link, Page) and read[1] is None:
                logger.info(f'{counter}: Хост {self.hostname} | URL {link.url} | Успешная загрузка страницы')
            elif isinstance(link, Page) and read[1] is not None:
                logger.info(f'{counter}: Хост {self.hostname} | URL {link.url} | Успешное чтение страницы')
            elif isinstance(link, Download) and read[1] is None:
                logger.info(f'{counter}: Хост {self.hostname} | URL {link.url} | Успешное скачивание файла')
            elif isinstance(link, Download) and read[1] is not None:
                logger.info(f'{counter}: Хост {self.hostname} | URL {link.url} | Успешное чтение файла')

            if not isinstance(link, Page):
                continue

            page: Page = link
            candidates: dict[Link, bool] = dict.fromkeys(
                (Link(url, self) for url in page.links_in_page_bidirectional),
                True
            )
            queue.extend(candidates)

        links_remaining = dict.fromkeys(queue, True)
        discovered.update(links_remaining)

        self._pages, self._downloads, self._links = [], [], []

        for link in discovered:
            self._links.append(link)
            if isinstance(link, Page):
                self._pages.append(link)
            elif isinstance(link, Download):
                self._downloads.append(link)

    def pages(
            self,
            selection: Literal['all', 'ok'] = 'all'
    ) -> list[Page]:
        match selection:
            case 'all':
                return self._pages
            case 'ok':
                return list(filter(lambda page: page.is_ok, self._pages))
            case _:
                return []

    def count_pages(
            self,
            selection: Literal['all', 'ok'] = 'all'
    ) -> int:
        match selection:
            case 'all':
                return len(self._pages)
            case 'ok':
                return sum(page.is_ok for page in self._pages)
            case _:
                return 0

    def links(
            self,
            selection: Literal['all', 'internal', 'external', 'download', 'page'] = 'all'
    ) -> list[str]:
        match selection:
            case 'internal':
                return [link.url for link in self._links if link.is_internal]
            case 'external':
                return [link.url for link in self._links if link.is_external]
            case 'download':
                return [link.url for link in self._downloads]
            case 'page':
                return [link.url for link in self._pages]
            case 'all':
                return [link.url for link in self._links]
            case _:
                return []

    def count_links(
            self,
            selection: Literal['all', 'internal', 'external', 'download', 'page'] = 'all'
    ) -> int:
        match selection:
            case 'internal':
                return sum(link.is_internal for link in self._links)
            case 'external':
                return sum(link.is_external for link in self._links)
            case 'download':
                return len(self._downloads)
            case 'page':
                return len(self._pages)
            case 'all':
                return len(self._links)
            case _:
                return 0

    async def resolve_dns(self) -> None:
        logger.info(f'Определение IPv4 хоста {self.hostname}')

        self.ip = await resolve_with_dns_asyncresolver(self.hostname) or \
                  await resolve_with_socket(self.hostname)

        if not self.ip:
            logger.warning(f'Не удалось определить IPv4 хоста {self.hostname}')

    async def get_registry_date(self) -> None:
        logger.info(f'Определение даты регистрации хоста {self.hostname}')

        self.registry_date = await get_domain_registry_date_whois(self.hostname) or \
                             await get_domain_registry_date_rdap(self.hostname) or \
                             await get_domain_registry_date_whois_ru(self.hostname)

        if not self.registry_date:
            logger.warning(f'Не удалось определить дату регистрации домена {self.hostname}')

    def owns_url(self, url: str) -> bool:
        hostname = urlsplit(url).hostname or ""
        return hostname.encode("idna").decode("ascii").removeprefix("www.") == self._hostname_ascii

    def find_inn(self) -> FindRequisiteResponse:
        try:
            if not self.inn:
                raise ValueError(f'Хосту {self.hostname} не присвоен ИНН')
            elif self.inn.lower() == 'нет данных':
                return FindRequisiteResponse('Нет данных', '', '', 'Нет данных')

            result = FindRequisiteResponse(self.inn, '', '', 'Не найден')

            # Проверка страниц и документов на содержание ИНН
            for resource in (*self.pages(), *self.downloads):
                try:
                    candidates: set[str] = resource.requisites_found - {self.ogrn}
                    if candidates:
                        result = FindRequisiteResponse(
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
            logger.error(f'Ошибка Host().check_inn: {e}')

    def find_ogrn(self) -> FindRequisiteResponse:
        try:
            if not self.ogrn:
                raise ValueError(f'Хосту {self.hostname} не присвоен ОГРН')
            elif self.ogrn.lower() == 'нет данных':
                return FindRequisiteResponse('Нет данных', '', '', 'Нет данных')

            result = FindRequisiteResponse(self.ogrn, '', '', 'Не найден')

            # Проверка страниц и документов на содержание ОГРН
            for resource in (*self.pages(), *self.downloads):
                try:
                    candidates: set[str] = resource.requisites_found - {self.inn}
                    if candidates:
                        result = FindRequisiteResponse(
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
            logger.error(f'Ошибка Host().check_ogrn: {e}')
            return FindRequisiteResponse('Нет данных', '', '', 'Нет данных')

    @property
    def downloads(self) -> list[Download]:
        return self._downloads

    @property
    def contains_company_name(self) -> ContainsCompanyNameResponse:
        page = next(filter(lambda page: page.contains_company_name, self._pages), None)
        return ContainsCompanyNameResponse(self.company, 'Содержит', page.url) if page else \
            ContainsCompanyNameResponse(self.company, 'Не содержит', '')

    @property
    def contains_copyright(self) -> ContainsCopyrightResponse:
        page = next(filter(lambda page: page.contains_copyright, self._pages), None)
        return ContainsCopyrightResponse('Содержит', page.url) if page else \
            ContainsCopyrightResponse('Не содержит', '')

    @property
    def contains_payment_rules(self) -> ContainsPaymentRulesResponse:
        best_url = ''
        best_score = 0

        for resource in (*self.pages(), *self.downloads):
            try:
                found, score = resource.contains_payment_rules
                if found and score > best_score:
                    best_url = resource.url
                    best_score = score
            except:
                pass

        return ContainsPaymentRulesResponse('Содержит', best_url) if best_url else \
            ContainsPaymentRulesResponse('Не содержит', best_url)

    @property
    def contains_user_agreement(self) -> ContainsUserAgreementResponse:
        best_url = ''
        best_score = 0

        for resource in (*self.pages(), *self.downloads):
            try:
                found, score = resource.contains_user_agreement
                if found and score > best_score:
                    best_url, best_score = resource.url, score
            except:
                pass

        return ContainsUserAgreementResponse('Содержит', best_url) if best_url else \
            ContainsUserAgreementResponse('Не содержит', '')

    @property
    def css_selector_blacklist(self) -> list[str]:
        return get_host_blacklist(self.hostname)

    @property
    def _hostname_ascii(self) -> str:
        return self.hostname.encode("idna").decode("ascii").lower().removeprefix("www.")

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Host) and self.hostname == other.hostname

    def __hash__(self) -> int:
        return hash(self.hostname)

    def __str__(self) -> str:
        return self.hostname

    @classmethod
    def import_csv(cls, path: Union[str, Path], encoding: Optional[str] = None) -> list['Host']:
        result: list[Host] = []
        path = Path(path)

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
                result.append(
                    cls(
                        hostname = row[1].strip(),
                        company = row[0].strip(),
                        inn = row[4].strip(),
                        ogrn = row[5].strip(),
                    )
                )

        return result

    @classmethod
    def export_to_excel(cls, path: Union[str, Path] = '.') -> Path:
        """Экспортировать все созданные экземпляры в единый отчет."""

        workbook = Workbook()
        sheet = workbook.active
        sheet.freeze_panes = 'C4'
        edge = Side(style = 'thin', color = 'FF000000')
        border = Border(left = edge, right = edge, top = edge, bottom = edge)
        for row in sheet.iter_rows(min_row = 1, max_row = max(3, len(cls._instances) + 3), max_col = 26):
            for cell in row:
                cell.border = border
        sheet.title = 'Отчет'
        green = PatternFill(fill_type = 'solid', fgColor = 'FF90EE90', bgColor = 'FF90EE90')
        red = PatternFill(fill_type = 'solid', fgColor = 'FFFFB6C1', bgColor = 'FFFFB6C1')
        orange = PatternFill(fill_type = 'solid', fgColor = 'FFFFCC66', bgColor = 'FFFFCC66')
        white = PatternFill(fill_type = 'solid', fgColor = 'FFFFFFFF', bgColor = 'FFFFFFFF')
        sheet['A1'] = 'Дата проверки:'
        sheet['B1'] = datetime.now().strftime('%d.%m.%Y')
        headers = ['Наименование', 'Адрес URL', 'Текущий IP', 'Ссылки на сайте',
                   'Копирайт на сайте', 'Регистрация домена', 'Пользовательское соглашение', 'Правила оплаты',
                   'Название организации', 'ИНН', 'ОГРН', 'Подозрительные ссылки']

        for col, header in enumerate(headers[:6], start = 1):
            sheet.cell(2, col, header)
            sheet.merge_cells(start_row = 2, start_column = col, end_row = 3, end_column = col)

        for col, header in zip((7, 9, 11, 14, 17, 20), headers[6:]):
            has_input = col in (11, 14, 17)
            sheet.cell(2, col, header)
            sheet.merge_cells(start_row = 2, start_column = col, end_row = 2, end_column = col + 1 + has_input)
            if has_input:
                sheet.cell(3, col, 'Искомое значение')
            sheet.cell(3, col + has_input, 'Результат проверки')
            sheet.cell(3, col + 1 + has_input, 'Доказательство')

        for col, header in enumerate(('Обнаружено ссылок', 'Внутренние ссылки', 'Внешние ссылки',
                                      'Сканировано страниц', 'Сканировано документов'), start = 22):
            sheet.cell(2, col, header)
            sheet.merge_cells(start_row = 2, start_column = col, end_row = 3, end_column = col)

        for row in sheet.iter_rows(min_row = 2, max_row = 3, max_col = 26):
            for cell in row:
                cell.alignment = Alignment(horizontal = 'center', vertical = 'center', wrap_text = True)
                cell.font = Font(name = 'Calibri', size = 11, bold = True)

        for start, end, color in ((7, 8, 'FFC5D9F1'), (9, 10, 'FFDDD9C4'),
                                  (11, 13, 'FFF2DCDB'), (14, 16, 'FFEBF1DE'),
                                  (17, 19, 'FFE4DFEC'), (20, 21, 'FFDAEEF3')):
            fill = PatternFill(fill_type = 'solid', fgColor = color)
            for row in sheet.iter_rows(min_row = 2, max_row = 3, min_col = start, max_col = end):
                for cell in row:
                    cell.fill = fill

        widths = [55.285, 19, 16.711, 15.855, 18, 19] + [19.57, 15.57] * 2 + [19.57, 19.57, 15.57] * 3 + [19.57,
                                                                                                          15.57] + [
                     20] * 5

        for col, width in enumerate(widths, start = 1):
            sheet.column_dimensions[get_column_letter(col)].width = width

        def resource_sheet(title, headers):
            resource = workbook.create_sheet(title)
            resource.append(headers)
            resource.freeze_panes = 'C2'
            for col, width in enumerate((40, 28, 65, 65, 20, 24)[:len(headers)], start = 1):
                resource.column_dimensions[get_column_letter(col)].width = width
                resource.cell(1, col).font = Font(name = 'Calibri', size = 11, bold = True)
            return resource

        broken_sheet = resource_sheet('Нерабочие ссылки', ['Компания', 'Хост', 'Ссылка на ресурс',
                                                           'Причина провала получения ответа на запрос'])
        links_sheet = resource_sheet('Обнаруженные ссылки',
                                     ['Компания', 'Хост', 'Изначальная ссылка', 'Финальная ссылка', 'Вид ссылки',
                                      'Внешняя/внутренняя ссылка'])
        workbook.move_sheet(links_sheet, offset = -1)

        for row, host in enumerate(cls._instances.keys(), start = 4):
            agreement = host.contains_user_agreement
            payment = host.contains_payment_rules
            company = host.contains_company_name
            copyright_result = host.contains_copyright
            inn = host.find_inn()
            ogrn = host.find_ogrn()
            pages = host.pages()
            page_responses = [(page.url, page.response) for page in pages]
            broken_urls = list(dict.fromkeys(url for url, response in page_responses
                                             if response is not None and response.ok is False))
            working_count = sum(response is not None and response.ok is True for _, response in page_responses)
            status = ('частично' if working_count and broken_urls else 'рабочие' if working_count
            else 'нерабочие' if broken_urls else 'нет данных')
            for link in host._links:
                outcome = host._outcomes.get(link.url)
                final_url = outcome.final_url if isinstance(outcome,
                                                            (PageResponse, DownloadResponse, InvalidResponse)) else ''
                external = (not host.owns_url(link.url) or
                            bool(final_url and not host.owns_url(final_url)) or
                            isinstance(outcome, InvalidResponse) and outcome.reason == 'external')
                kind = 'Страница' if isinstance(link, Page) else 'Документ' if isinstance(link,
                                                                                          Download) else 'Неизвестно'
                links_sheet.append([host.company, host.hostname, link.url, final_url, kind,
                                    'Внешняя' if external else 'Внутренняя'])
                if isinstance(outcome, InvalidResponse) and outcome.reason in ('error', 'timeout'):
                    reason = 'Таймаут' if outcome.reason == 'timeout' else outcome.detail or 'Ошибка запроса'
                    broken_sheet.append([host.company, host.hostname, link.url, reason])
                elif isinstance(outcome, PageResponse) and not outcome.ok:
                    broken_sheet.append([host.company, host.hostname, link.url, f'HTTP {outcome.status_code}'])
            values = [host.company, host.hostname, host.ip,
                      status,
                      'есть' if copyright_result.result == 'Содержит' else 'отсутствует',
                      datetime(host.registry_date.year, host.registry_date.month,
                               host.registry_date.day) if host.registry_date else 'Нет данных',
                      'есть' if agreement.result == 'Содержит' else 'отсутствует', agreement.evidence,
                      'есть' if payment.result == 'Содержит' else 'отсутствует', payment.evidence.split(', ')[0],
                      host.company, 'есть' if company.result == 'Содержит' else 'отсутствует', company.evidence,
                      host.inn, ('нет данных' if not host.inn or inn is None or inn.result in (
                    'Нет данных', 'Не удалось проверить')
                                 else 'совпадение' if inn.result == 'Совпадает'
                else 'несовпадение' if inn.result == 'Не совпадает' else 'не обнаружено'), inn.evidence if inn else '',
                      host.ogrn, ('нет данных' if not host.ogrn or ogrn is None or ogrn.result in (
                    'Нет данных', 'Не удалось проверить')
                                  else 'совпадение' if ogrn.result == 'Совпадает'
                else 'несовпадение' if ogrn.result == 'Не совпадает' else 'не обнаружено'),
                      ogrn.evidence if ogrn else '',
                      'отсутствуют', '',
                      host.count_links('all'), host.count_links('internal'), host.count_links('external'),
                      host.count_pages('all'), host.count_links('download')]

            for col, value in enumerate(values, start = 1):
                cell = sheet.cell(row, col)
                cell.alignment = Alignment(horizontal = 'left', vertical = 'center')
                cell.value = value
                if col == 6 and host.registry_date:
                    cell.number_format = 'dd.mm.yyyy'
                if col in (8, 10, 13, 16, 19, 21) and value:
                    cell.hyperlink = value

            sheet.cell(row, 6).fill = white

            # Задаем исходный цвет сразу, а правила ниже обновят его при изменении результата.
            for col in (4, 5, 7, 9, 12, 15, 18, 20):
                result = values[col - 1]
                fill = (white if result == 'нет данных' else
                        orange if result in ('частично', 'не обнаружено') else
                        green if result in ('рабочие', 'есть', 'отсутствуют', 'совпадение') else red)
                sheet.cell(row, col).fill = fill
                if col >= 7:
                    sheet.cell(row, col + 1).fill = fill

        broken_sheet.auto_filter.ref = f'A1:D{broken_sheet.max_row}'
        links_sheet.auto_filter.ref = f'A1:F{links_sheet.max_row}'

        end = max(4, len(cls._instances) + 3)

        for result_col, last_col, positive, negative in (
                ('D', 'D', 'рабочие', 'нерабочие'), ('E', 'E', 'есть', 'отсутствует'),
                ('G', 'H', 'есть', 'отсутствует'), ('I', 'J', 'есть', 'отсутствует'),
                ('L', 'M', 'есть', 'отсутствует'), ('O', 'P', 'совпадение', 'несовпадение'),
                ('R', 'S', 'совпадение', 'несовпадение'), ('T', 'U', 'есть', 'отсутствует'),
        ):
            target = f'{result_col}4:{last_col}{end}'

            for text, fill in ((positive, green), (negative, red)):
                sheet.conditional_formatting.add(
                    target,
                    FormulaRule(formula = [f'${result_col}4="{text}"'], fill = fill)
                )

            if result_col in ('O', 'R'):
                sheet.conditional_formatting.add(
                    target,
                    FormulaRule(formula = [f'${result_col}4="нет данных"'], fill = white)
                )
                sheet.conditional_formatting.add(
                    target,
                    FormulaRule(formula = [f'${result_col}4="не обнаружено"'], fill = orange)
                )
            if result_col == 'D':
                sheet.conditional_formatting.add(
                    target,
                    FormulaRule(formula = [f'${result_col}4="частично"'], fill = orange)
                )
                sheet.conditional_formatting.add(
                    target,
                    FormulaRule(formula = [f'${result_col}4="нет данных"'], fill = white)
                )
            if result_col == 'T':
                sheet.conditional_formatting.add(
                    target,
                    FormulaRule(formula = [f'${result_col}4="отсутствуют"'], fill = green)
                )

        for formula, fill in (
                ('AND(ISNUMBER($F4),TODAY()-$F4<90)', red),
                ('AND(ISNUMBER($F4),TODAY()-$F4>=90,TODAY()-$F4<365)', orange),
                ('AND(ISNUMBER($F4),TODAY()-$F4>=365)', green),
        ):
            sheet.conditional_formatting.add(f'F4:F{end}', FormulaRule(formula = [formula], fill = fill))
        sheet.conditional_formatting.add(
            f'F4:F{end}', FormulaRule(formula = ['$F4="Нет данных"'], fill = white)
        )

        directory = Path(path)
        directory.mkdir(parents = True, exist_ok = True)
        report = directory / f'Отчет {datetime.now():%d-%m-%Y %H-%M}.xlsx'
        workbook.save(report)

        return report
