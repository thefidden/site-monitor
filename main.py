import argparse
import asyncio
import csv
import re
from collections.abc import AsyncIterator, Generator
from functools import cached_property
from io import StringIO
from itertools import chain
from pathlib import Path
from typing import Literal, NamedTuple
from urllib.parse import urljoin, urlsplit, urlunsplit

import dns.resolver
from bs4 import BeautifulSoup
from lxml import etree, html as lxml_html
from playwright.async_api import Browser, BrowserContext, Error, async_playwright
from w3lib.url import canonicalize_url


class HostInput(NamedTuple):
    host: str
    inn: str
    ogrn: str


class RenderedResponse(NamedTuple):
    status_code: int
    text: str
    base_url: str
    url: str


BROWSER_CHROMIUM: Browser | None = None
BROWSER_CONTEXT: BrowserContext | None = None
MAX_TABS = 5
TAB_LIMIT = asyncio.Semaphore(MAX_TABS)


class Requisite(NamedTuple):
    kind: str
    label: str
    number: str


LABELS = {
    "inn": r"ИНН|БИН|ИИН|TIN|налоговый\s+номер|tax\s+(?:identification\s+)?(?:number|ID)",
    "ogrn": r"ОГРНИП|ОГРН",
    "registration": (
        r"регистрационный\s+номер|рег\.\s*номер|reg\.(?:\s*no\.?)?"
        r"|(?:(?:business|company)\s+)?registration\s+(?:number|no\.?)"
        r"|company\s+(?:number|no\.?)"
    ),
}
LABEL_TYPES = {kind: re.compile(pattern, re.I) for kind, pattern in LABELS.items()}
LABEL = rf"(?:{'|'.join(LABELS.values())})"
SPACE = r"[ \t\u00a0\u202f]"
DASH = r"[-‑–—]"
NUMBER = rf"(?:[0-9]{{1,3}}(?:{SPACE}+[0-9]{{3}})+|[0-9]+(?:{SPACE}*{DASH}{SPACE}*[0-9]+)*)"
REQUISITE = re.compile(
    rf"(?<!\w)(?P<label>{LABEL}(?:\s*(?:/\s*(?:{LABEL}|КПП)|\(\s*{LABEL}\s*\)))*)"
    rf"(?![^\W\d])(?:\s*[:№#–—-])*\s*(?P<number>{NUMBER})(?!\w|{DASH}[0-9])",
    re.I,
)


def normalize_number(value: str) -> str:
    number = re.sub(rf"\s|{DASH}", "", value)
    return number if number.isascii() and number.isdecimal() else ""


def extract_requisites(source: str) -> set[Requisite] | None:
    """Вернуть реквизиты или None, если у страницы нет текста."""
    if not source.strip():
        return None

    try:
        body = lxml_html.document_fromstring(source).find("body")
    except etree.ParserError:
        return None
    if body is None:
        return None

    for node in body.xpath(".//script | .//style | .//template | .//noscript | .//svg"):
        node.drop_tree()

    blocks = body.iter(
        "address", "article", "br", "dd", "div", "dt", "footer", "header",
        "h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "section", "td", "th", "tr",
    )
    # В колонке flex-col даже соседние span отображаются отдельными строками.
    column_items = body.xpath(
        ".//*[@class and contains(concat(' ', normalize-space(@class), ' '), ' flex-col ')]/*"
    )
    for node in chain(blocks, column_items):
        node.text = "\n" + (node.text or "")
        node.tail = "\n" + (node.tail or "")

    content = body.text_content().strip()
    if not content:
        return None

    result: set[Requisite] = set()
    for match in REQUISITE.finditer(content):
        label = " ".join(match["label"].split())
        number = " ".join(match["number"].split())
        kinds = [kind for kind, pattern in LABEL_TYPES.items() if pattern.search(label)]
        if len(normalize_number(number)) >= 6 and not {"inn", "ogrn"}.issubset(kinds):
            result.add(Requisite(kinds[0], label, number))
    return result


def get_browser(browser: Literal["chromium"]) -> Browser:
    match browser:
        case "chromium":
            if BROWSER_CHROMIUM is None:
                raise RuntimeError("Браузер Chromium еще не запущен")
            return BROWSER_CHROMIUM

        case _:
            raise ValueError("Указано некорректное название браузера")


def normalize_url(url: str, hostname: str) -> str:
    if url.startswith("/"):
        url = urljoin(hostname, url)

    parts = urlsplit(canonicalize_url(url))

    if parts.scheme == "http" or not parts.scheme:
        parts = parts._replace(scheme="https")

    return str(urlunsplit(parts))


class Host:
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

        self._pages: dict[str, Page] = {}
        self.checked_pages = 0
        self.requisites: dict[Requisite, list[str]] = {}

        Host._instances.append(self)

    async def pages_width_search(self, depth: int = 2) -> AsyncIterator["Page"]:
        root: Page = Page(f"https://{self.hostname}/", self)
        self._pages: dict[str, Page] = {root.url: root}

        discovered: set[Page] = {root}
        pages_matrix: list[list[Page]] = [[root]]

        yield root

        while len(pages_matrix) < depth:
            pages_matrix.append([])

            for page in pages_matrix[-2]:
                try:
                    await page.load_response

                    for link in page.links_in_page:
                        candidate = Page(link, self)

                        if candidate not in discovered:
                            discovered.add(candidate)
                            self._pages[candidate.url] = candidate

                            if not candidate.is_external:
                                pages_matrix[-1].append(candidate)

                            yield candidate

                except Exception as e:
                    print(f"Ошибка поиска ссылок на странице {page.url}")
                    print(f"\t{e}")

    @property
    def pages(self) -> Generator["Page", None, None]:
        yield from self._pages.values()

    @property
    def internal_pages(self) -> Generator["Page", None, None]:
        for page in self._pages.values():
            if not page.is_external:
                yield page

    @property
    def external_pages(self) -> Generator["Page", None, None]:
        for page in self._pages.values():
            if page.is_external:
                yield page

    @cached_property
    def ip(self) -> str:
        try:
            return dns.resolver.resolve(self.hostname, "A")[0].to_text()

        except Exception as e:
            print(f"Ошибка определения IP-адреса хоста {self.hostname}:")
            print(f"\t{e}")
            return ""

    def check_requisites(self, source: str, html: str) -> None:
        requisites = extract_requisites(html)
        if requisites is not None:
            self.checked_pages += 1
            for requisite in sorted(requisites):
                self.requisites.setdefault(requisite, []).append(source)

    def compare_requisite(
        self, field: Literal["inn", "ogrn"]
    ) -> tuple[str, list[Requisite]]:
        expected = normalize_number(self.inn_trusted if field == "inn" else self.ogrn_trusted)

        if not expected:
            return "Нет номера в CSV", []
        if not self.checked_pages:
            return "Нет HTML с текстом для проверки", []

        kinds = {"inn"} if field == "inn" else {"ogrn", "registration"}
        candidates = [item for item in self.requisites if item.kind in kinds]
        matches = [item for item in candidates if normalize_number(item.number) == expected]
        if matches:
            return "Совпадает", matches

        if field == "inn":
            matches = [
                item for item in self.requisites
                if item.kind == "registration" and normalize_number(item.number) == expected
            ]
            if matches:
                return "Совпадает только как регистрационный номер", matches

        if candidates:
            return "Не совпадает", candidates

        return "Не найдено в проверенных страницах", []

    @cached_property
    def _hostname_ascii(self) -> str:
        return self.hostname.encode("idna").decode("ascii").lower().removeprefix("www.")

    def owns_url(self, url: str) -> bool:
        hostname = urlsplit(url).hostname or ""
        return hostname.removeprefix("www.") == self._hostname_ascii

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Host) and self.hostname == other.hostname

    def __hash__(self) -> int:
        return hash(self.hostname)

    def __str__(self) -> str:
        return self.hostname

    @classmethod
    def get_all_instances(cls) -> Generator["Host", None, None]:
        yield from cls._instances

    @classmethod
    def import_csv_bulk(
            cls, csv_path: str, encoding: str | None = None
    ) -> Generator["Host", None, None]:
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


class Page:
    def __init__(self, url: str, host: Host) -> None:
        self.host: Host = host
        self.url: str = url
        self._normalize_url()
        self._response: RenderedResponse | None = None

    @property
    async def load_response(self) -> RenderedResponse | None:
        if self._response is not None:
            return self._response

        try:
            async with TAB_LIMIT:
                if BROWSER_CONTEXT is None:
                    raise RuntimeError("Контекст браузера еще не создан")
                tab = await BROWSER_CONTEXT.new_page()
                await tab.route(
                    "**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,mp4}",
                    lambda route: route.abort(),
                )

                try:
                    response = await tab.goto(
                        self.url, wait_until="domcontentloaded", timeout=15000
                    )
                    if response is not None:
                        self._response = RenderedResponse(
                            status_code=response.status,
                            text=await tab.content(),
                            base_url=await tab.evaluate("document.baseURI"),
                            url=response.url,
                        )
                finally:
                    await tab.close()

        except Error as e:
            print(f"Ошибка получения ответа от {self.url}:")
            print(f"\t{e}")

        return self._response

    @cached_property
    def is_external(self) -> bool:
        return not self.host.owns_url(self.url)

    @cached_property
    def is_internal(self) -> bool:
        return not self.is_external

    @property
    async def available(self) -> bool:
        response = await self.load_response
        return response is not None and response.status_code == 200

    @property
    async def html(self) -> str:
        response = await self.load_response
        return response.text if response is not None else ""

    @property
    def links_in_page(self) -> Generator[str, None, None]:
        if (
            self._response is None
            or self._response.status_code != 200
            or not self.host.owns_url(self._response.url)
        ):
            return

        soup = BeautifulSoup(self._response.text, "lxml")

        for tag in soup.select("a[href], div[href], div[data-download-url]"):
            value = (
                tag.get("href")
                if tag.has_attr("href")
                else tag.get("data-download-url")
                if tag.has_attr("data-download-url")
                else None
            )

            if (
                    not isinstance(value, str)
                    or not (value := value.strip())
                    or value.startswith("#")
            ):
                continue

            url = urljoin(self._response.base_url, value)

            if urlsplit(url).scheme in {"http", "https"}:
                yield url

    def _normalize_url(self) -> None:
        if self.url.startswith("/"):
            self.url = urljoin(f"https://{self.host.hostname}/", self.url)

        parts = urlsplit(canonicalize_url(self.url))

        if parts.scheme == "http":
            parts = parts._replace(scheme="https")

        self.url = str(urlunsplit(parts))

    def save_html(self, html: str) -> bool:
        name = self.url.replace(":", "-")

        while '//' in name:
            name = name.replace('//', '/')

        name = name.replace('/', '-')
        name = re.sub(r'[<>"\\|?*]', lambda match: f"%{ord(match[0]):02X}", name)
        path = Path("html", self.host.hostname, f"{name}.html")

        try:
            print(f'Сохранение страницы {self.url} в {path}')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(html, encoding="utf-8")

            print(f'Страница {self.url} успешно сохранена в {path}')
            return True

        except Exception as e:
            print(f'Ошибка сохранения страницы {self.url}:')
            print(f'\t{e}')

        return False

    def __eq__(self, other: object) -> bool:
        return (
                isinstance(other, Page)
                and self.url == other.url
                and self.host == other.host
        )

    def __str__(self) -> str:
        return self.url

    def __hash__(self) -> int:
        return hash((self.url, self.host))


def print_requisites(host: Host) -> None:
    print(f"{host.hostname} | HTML с текстом: {host.checked_pages}")
    inn = host.compare_requisite("inn")
    ogrn = host.compare_requisite("ogrn")
    for label, expected, (status, evidence) in (
        ("ИНН", host.inn_trusted, inn),
        ("ОГРН", host.ogrn_trusted, ogrn),
    ):
        print(f"  {label} [{expected or '—'}]: {status}")
        for item in evidence:
            print(f"    {item.label} {item.number} — {host.requisites[item][0]}")

    if inn[0] == ogrn[0] == "Совпадает":
        inn_pages = {page for item in inn[1] for page in host.requisites[item]}
        ogrn_pages = {page for item in ogrn[1] for page in host.requisites[item]}
        if common := inn_pages & ogrn_pages:
            print(f"  Оба номера на одной странице: {min(common)}")
        else:
            print("  Оба номера найдены только на разных страницах")


def check_saved_host(host: Host) -> None:
    for path in sorted(Path("html", host.hostname).rglob("*.html")):
        host.check_requisites(str(path), path.read_text(encoding="utf-8-sig"))


async def check_host(host: Host) -> None:
    ip = await asyncio.to_thread(lambda: host.ip)

    print(f"Хост {host.hostname}, IPv4 {ip}:")

    number = 0
    async for page in host.pages_width_search(depth=1):
        number += 1
        print(f"{host.hostname} — {number}: {page}")

        if page.is_internal:
            response = await page.load_response
            if response and response.status_code == 200 and host.owns_url(response.url):
                host.check_requisites(response.url, response.text)
                page.save_html(response.text)


async def main(hosts: list[Host]) -> None:
    global BROWSER_CHROMIUM, BROWSER_CONTEXT, TAB_LIMIT

    TAB_LIMIT = asyncio.Semaphore(MAX_TABS)

    async with async_playwright() as playwright:
        try:
            BROWSER_CHROMIUM = await playwright.chromium.launch(
                headless=False,
                chromium_sandbox=True,
                args=[
                    '--blink-settings=imagesEnabled=false',
                    '--autoplay-policy=document-user-activation-required',
                    '--disable-gpu',
                    '--disable-software-rasterizer',
                    '--disable-dev-shm-usage',
                    '--disable-extensions',
                    '--disable-component-extensions-with-background-pages',
                    '--disable-background-networking',
                    '--disable-sync',
                    '--disable-translate',
                    '--mute-audio',
                    '--disable-default-apps',
                    '--no-first-run',
                    '--disable-background-timer-throttling',
                    '--disable-backgrounding-occluded-windows',
                    '--disable-renderer-backgrounding',
                    '--wm-window-animations-disabled'
                ]
            )
            BROWSER_CONTEXT = await BROWSER_CHROMIUM.new_context()
            await asyncio.gather(*(check_host(host) for host in hosts))

            for host in hosts:
                print_requisites(host)
                print()

        except Exception as e:
            print(f'Ошибка выполнения программы: {e}')

        finally:
            if BROWSER_CONTEXT is not None:
                await BROWSER_CONTEXT.close()
            if BROWSER_CHROMIUM is not None:
                await BROWSER_CHROMIUM.close()

            BROWSER_CONTEXT = None
            BROWSER_CHROMIUM = None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Сверка реквизитов из websites_ip.csv")
    parser.add_argument("--offline", action="store_true", help="Проверить HTML из каталога html")
    args = parser.parse_args()
    hosts = list(Host.import_csv_bulk("websites_ip.csv"))
    if args.offline:
        for host in hosts:
            check_saved_host(host)
            print_requisites(host)
    else:
        asyncio.run(main(hosts))
